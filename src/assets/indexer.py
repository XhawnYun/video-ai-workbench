"""
CLIP素材索引器 — 为素材生成多模态嵌入向量。

使用 CLIP 模型将图片/视频帧编码为固定维度向量，
支持中文检索（Chinese-CLIP / ViT-B-32）。

依赖: pip install open-clip-torch torch Pillow
"""

import os
import json
import pickle
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger

from src.config import get_config
from src.db import get_session
from src.models import Asset


class AssetIndexer:
    """为素材库中的媒体文件生成CLIP嵌入向量。"""

    def __init__(
        self,
        model_name: Optional[str] = None,
        pretrained: Optional[str] = None,
        device: Optional[str] = None,
    ):
        cfg = get_config()
        self.model_name = model_name or cfg.assets.clip_model
        self.pretrained = pretrained or cfg.assets.get("clip_pretrained", "openai")
        self.device = device or self._resolve_device(cfg.assets.clip_device)
        self.embedding_dim = cfg.assets.embedding_dim
        self.frame_interval = cfg.assets.frame_sample_interval

        self._model = None
        self._preprocess = None
        self._tokenizer = None

    @staticmethod
    def _resolve_device(configured: str) -> str:
        """自动选择设备：cuda 可用则用 cuda，否则回退 cpu。"""
        if configured == "cuda":
            try:
                import torch
                if torch.cuda.is_available():
                    return "cuda"
                logger.info("CUDA 不可用，回退到 CPU")
            except ImportError:
                pass
        return "cpu"

    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def _load_model(self):
        """延迟加载CLIP模型（避免启动时加载大模型）。"""
        if self._model is not None:
            return

        logger.info(f"加载CLIP模型: {self.model_name} (pretrained={self.pretrained}, device={self.device})")

        try:
            import torch
            import open_clip

            # create_model_and_transforms 返回 (model, preprocess_train, preprocess_val)
            self._model, _, self._preprocess = open_clip.create_model_and_transforms(
                self.model_name, pretrained=self.pretrained,
            )
            self._tokenizer = open_clip.get_tokenizer(self.model_name)
            self._model = self._model.to(self.device)
            self._model.eval()
            logger.info("CLIP模型加载完成")
        except ImportError:
            raise ImportError(
                "请安装依赖: pip install open-clip-torch torch"
            )
        except Exception as e:
            logger.error(f"CLIP模型加载失败: {e}")
            raise

    def encode_text(self, text: str) -> np.ndarray:
        """将文本编码为归一化嵌入向量。"""
        self._load_model()
        import torch

        with torch.no_grad():
            tokenizer_output = self._tokenizer([text])
            text_features = self._model.encode_text(tokenizer_output)
            text_features = text_features / text_features.norm(dim=-1, keepdim=True)
            return text_features.cpu().numpy().flatten()

    def encode_image(self, image_path: str | Path) -> np.ndarray:
        """将图片编码为归一化嵌入向量。"""
        self._load_model()
        import torch
        from PIL import Image

        with torch.no_grad():
            img = Image.open(image_path).convert("RGB")
            img_tensor = self._preprocess(img).unsqueeze(0).to(self.device)
            img_features = self._model.encode_image(img_tensor)
            img_features = img_features / img_features.norm(dim=-1, keepdim=True)
            return img_features.cpu().numpy().flatten()

    def encode_video_frame(
        self, video_path: str | Path, time_sec: float = -1
    ) -> Optional[np.ndarray]:
        """提取视频代表帧并编码。

        time_sec < 0 时自动取中间帧（总时长的一半）；
        time_sec >= 0 时取指定秒数处的帧。
        """
        try:
            import cv2

            cap = cv2.VideoCapture(str(video_path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

            if time_sec < 0:
                duration = total_frames / max(fps, 1)
                time_sec = duration / 2.0  # 中间帧

            target_frame = int(time_sec * fps)
            target_frame = min(target_frame, total_frames - 1)

            cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
            ret, frame = cap.read()
            cap.release()

            if not ret or frame is None:
                return None

            # 写临时帧 → 编码 → 清理（使用配置的 temp_dir，确保不写 C 盘）
            cfg = get_config()
            temp_dir = cfg.get("temp_dir", None) if cfg else None
            tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False, dir=temp_dir)
            tmp_path = tmp.name
            try:
                cv2.imwrite(tmp_path, frame)
                return self.encode_image(tmp_path)
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        except Exception as e:
            logger.debug(f"视频帧提取失败 [{video_path}]: {e}")
            return None


def build_clip_index(library_type: str = "production", media_type: str = "video", limit: int = 50) -> dict:
    """Phase 1.8: extract frames from videos + generate CLIP embeddings.
    Saves to assets/index/clip_index.json.
    """
    from pathlib import Path
    from src.db import get_session
    from src.models import Asset

    indexer = AssetIndexer()
    index_file = Path("assets/index/clip_index.json")
    index_file.parent.mkdir(parents=True, exist_ok=True)

    # Load existing index if present
    existing = {}
    if index_file.exists():
        existing = json.loads(index_file.read_text("utf-8"))
        existing = {r["asset_path"]: r for r in existing.get("records", [])}

    session = get_session()
    # Filter by library_type via tags
    query = session.query(Asset).filter(Asset.media_type == media_type)
    all_assets = query.all()
    session.close()

    # Filter by library_type (if no tagged assets exist, use all)
    candidates = []
    for a in all_assets:
        tags = a.tags or []
        lib = "unknown"
        for t in tags:
            if t.startswith("lib:"):
                lib = t[4:]
                break
        if not library_type or lib == library_type:
            candidates.append(a)
    # Fallback: if no lib-tagged assets, use all
    if not candidates and library_type:
        logger.info(f"No lib-tagged assets found, using all {media_type} assets")
        candidates = list(all_assets)

    records = []
    total = min(len(candidates), limit)
    done = 0
    logger.info(f"Building CLIP index for {total} {library_type} {media_type} assets...")

    for a in candidates[:limit]:
        fp = Path(a.file_path)
        if not fp.exists():
            continue
        # Determine frame times
        dur = a.duration_sec or 5.0
        frame_times = []
        if dur <= 8:
            frame_times = [dur * 0.5]
        elif dur <= 30:
            frame_times = [dur * 0.2, dur * 0.5, dur * 0.8]
        else:
            step = max(5.0, dur / 6)
            t = step
            while t < dur - 1:
                frame_times.append(t)
                t += step

        for ft in frame_times:
            try:
                emb = indexer.encode_video_frame(fp, time_sec=ft)
                if emb is not None:
                    records.append({
                        "asset_path": str(fp.resolve()),
                        "frame_time": round(ft, 1),
                        "media_type": a.media_type,
                        "library_type": lib,
                        "asset_domain": a.scene_category or "",
                        "asset_category": a.scene_category or "",
                        "embedding": emb.tolist(),
                        "resolution": a.resolution or "",
                        "duration": a.duration_sec or 0,
                        "tags": a.tags or [],
                    })
            except Exception as e:
                logger.debug(f"Frame extraction failed [{fp.name}@{ft:.1f}s]: {e}")
        done += 1
        if done % 5 == 0:
            logger.info(f"  Indexed {done}/{total} videos...")

    index_file.write_text(json.dumps({
        "records": records,
        "total_frames": len(records),
        "total_videos": total,
        "library_type": library_type,
        "backend": "CLIP_INDEX",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"CLIP index saved: {index_file} ({len(records)} frames from {total} videos)")
    return {"path": str(index_file), "frames": len(records), "videos": total}


    def index_asset(self, asset_id: int) -> bool:
        """为单个素材生成嵌入并更新数据库。

        Returns:
            True 表示成功或已有嵌入，False 表示失败。
        """
        session = get_session()
        try:
            asset = session.query(Asset).filter(Asset.id == asset_id).first()
            if asset is None:
                logger.warning(f"素材不存在: id={asset_id}")
                return False

            if asset.clip_embedding is not None:
                logger.debug(f"素材已有嵌入，跳过: id={asset_id}")
                return True

            embedding = None
            if asset.media_type == "image":
                embedding = self.encode_image(asset.file_path)
            elif asset.media_type == "video":
                # 自动取中间帧
                embedding = self.encode_video_frame(asset.file_path, time_sec=-1)

            if embedding is not None:
                asset.clip_embedding = pickle.dumps(embedding)
                session.commit()
                return True
            return False

        except Exception as e:
            session.rollback()
            logger.error(f"索引素材失败 [id={asset_id}]: {e}")
            return False
        finally:
            session.close()

    def index_all(
        self, source: Optional[str] = None, batch_size: int = 32
    ) -> dict:
        """为素材库中所有未索引的素材生成嵌入。

        批量处理，每 batch_size 条提交一次，防止内存溢出。

        Args:
            source: 限定来源 (None=全部)
            batch_size: 批量提交大小
        Returns:
            {"total": int, "indexed": int, "failed": int}
        """
        self._load_model()

        session = get_session()
        query = session.query(Asset).filter(Asset.clip_embedding.is_(None))
        if source:
            query = query.filter(Asset.source == source)

        assets = query.all()
        total = len(assets)
        indexed = 0
        failed = 0

        logger.info(f"开始批量索引: {total} 个素材待处理")

        for i, asset in enumerate(assets):
            try:
                embedding = None
                if asset.media_type == "image":
                    embedding = self.encode_image(asset.file_path)
                elif asset.media_type == "video":
                    # 自动取中间帧
                    embedding = self.encode_video_frame(asset.file_path, time_sec=-1)

                if embedding is not None:
                    asset.clip_embedding = pickle.dumps(embedding)
                    indexed += 1
                else:
                    failed += 1

            except Exception as e:
                logger.warning(f"素材 {asset.file_path}: {e}")
                failed += 1

            if (i + 1) % batch_size == 0:
                session.commit()
                session.flush()
                logger.info(f"索引进度: {i+1}/{total}")

        session.commit()
        session.close()
        logger.info(f"批次索引完成: 成功 {indexed}, 失败 {failed}")
        return {"total": total, "indexed": indexed, "failed": failed}


# ═══════════════════════════════════════════════════════════════
# 命令行测试入口
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import argparse
    import os

    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    parser = argparse.ArgumentParser(description="CLIP素材索引器")
    parser.add_argument("--source", default=None,
                        help="限定来源 (local/crawler/manual)")
    parser.add_argument("--batch-size", type=int, default=32,
                        help="批量提交大小 (默认: 32)")
    parser.add_argument("--model", default=None,
                        help="CLIP模型名 (默认: config中的clip_model)")
    parser.add_argument("--device", default=None,
                        help="设备: cpu/cuda (默认: auto)")
    parser.add_argument("--pretrained", default=None,
                        help="预训练权重 (默认: openai, 中文可选 laion2b_s34b_b79k)")
    parser.add_argument("--encode-one", type=int, default=None,
                        help="测试：为单个素材ID生成嵌入")
    args = parser.parse_args()

    indexer = AssetIndexer(model_name=args.model, pretrained=args.pretrained, device=args.device)

    if args.encode_one:
        ok = indexer.index_asset(args.encode_one)
        print(f"索引素材 #{args.encode_one}: {'成功' if ok else '失败'}")
    else:
        result = indexer.index_all(source=args.source, batch_size=args.batch_size)
        print(f"结果: {result}")
