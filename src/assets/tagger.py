"""
自动打标 — 使用CLIP zero-shot分类为素材自动生成标签。

可配置标签类别（场景、风格、色调等），对每个素材进行多标签分类。
"""

from typing import Optional

from loguru import logger

from src.config import get_config
from src.db import get_session
from src.models import Asset
from .indexer import AssetIndexer


# 默认标签体系
DEFAULT_CATEGORIES = {
    "scene": [
        "室内", "室外", "办公室", "咖啡厅", "街道", "自然风光",
        "城市夜景", "商场", "居家", "工作室",
    ],
    "style": [
        "科技感", "简约", "复古", "时尚", "可爱", "商务",
        "文艺", "炫酷", "温暖", "冷淡",
    ],
    "composition": [
        "人物特写", "产品展示", "文字排版", "风景大片",
        "手持拍摄", "固定机位", "俯拍", "平拍",
    ],
    "dominant_color": [
        "暖色调", "冷色调", "黑白", "高饱和", "低饱和",
        "蓝色系", "红色系", "绿色系", "黄色系",
    ],
}


class AssetTagger:
    """基于CLIP zero-shot的自动打标器。"""

    def __init__(
        self,
        categories: Optional[dict] = None,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
    ):
        cfg = get_config()
        self.categories = categories or DEFAULT_CATEGORIES
        self._indexer = AssetIndexer(model_name, device)
        self._labels_cache: dict[str, tuple] = {}  # category -> (label_texts, text_embeddings)

    def tag_asset(self, asset_id: int, confidence_threshold: float = 0.3) -> list[str]:
        """为单个素材打标。

        Args:
            asset_id: 素材ID
            confidence_threshold: 置信度阈值
        Returns:
            标签列表 (如 ["科技感", "室内", "冷色调"])
        """
        session = get_session()
        try:
            asset = session.query(Asset).filter(Asset.id == asset_id).first()
            if asset is None:
                return []

            # 获取图片嵌入
            indexer = self._get_indexer()
            embedding = None
            if asset.media_type == "image":
                embedding = indexer.encode_image(asset.file_path)
            elif asset.media_type == "video":
                embedding = indexer.encode_video_frame(asset.file_path, time_sec=2.0)

            if embedding is None:
                logger.warning(f"无法为素材 {asset.file_path} 生成嵌入")
                return []

            # 对每个类别进行zero-shot分类
            all_tags = []
            for category, labels in self.categories.items():
                top_label, confidence = self._classify(embedding, labels)
                if confidence >= confidence_threshold:
                    all_tags.append(top_label)

            # 更新数据库
            asset.tags = all_tags
            session.commit()

            return all_tags

        except Exception as e:
            session.rollback()
            logger.error(f"打标失败 [id={asset_id}]: {e}")
            return []
        finally:
            session.close()

    def tag_all(self, source: Optional[str] = None, confidence_threshold: float = 0.3) -> dict:
        """批量为素材库中所有素材打标。

        Returns:
            {"total": int, "tagged": int, "failed": int}
        """
        session = get_session()
        query = session.query(Asset)
        if source:
            query = query.filter(Asset.source == source)

        assets = query.all()
        session.close()

        total = len(assets)
        tagged = 0
        failed = 0

        logger.info(f"开始批打标: {total} 个素材")

        for asset in assets:
            result = self.tag_asset(asset.id, confidence_threshold)
            if result:
                tagged += 1
            else:
                failed += 1

        logger.info(f"打标完成: 成功 {tagged}, 失败 {failed}")
        return {"total": total, "tagged": tagged, "failed": failed}

    def _get_indexer(self) -> AssetIndexer:
        return self._indexer

    def _classify(self, image_embedding, labels: list[str]) -> tuple[str, float]:
        """使用CLIP zero-shot对图片进行分类。

        Returns:
            (最佳标签, 置信度)
        """
        import numpy as np

        indexer = self._get_indexer()

        best_label = labels[0]
        best_score = -1.0

        for label in labels:
            text_prompt = f"这是一张{label}的图片"
            try:
                text_emb = indexer.encode_text(text_prompt)
                score = float(np.dot(image_embedding.flatten(), text_emb.flatten()))
                if score > best_score:
                    best_score = score
                    best_label = label
            except Exception:
                continue

        return best_label, best_score
