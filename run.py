#!/usr/bin/env python
"""短视频AI运营工作台 — 命令行入口"""

import sys
import os
import argparse
from datetime import datetime
from pathlib import Path

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

# ============================================================
# Phase 1.5: Production Mode Presets
# ============================================================
PRODUCTION_MODES = {
    "short_drama_commentary": {
        "label": "短剧解说模式",
        "nick": "短剧解说",
        "rewrite_mode": "hybrid", "audio_policy": "voiceover",
        "subtitle_mode": "generated", "subtitle_policy": "cover_source_full", "bgm_volume": 0.14,
        "asset_domain": "short_drama", "use_tts": True,
        "prefer_tag": "dialogue,conflict,reaction,stage",
        "exclude_tag": "fitness,scenery,test,low_quality",
        "strict_asset_quality": True,
        "hard_subtitle_policy": "reject", "motion_strength": "none",
        "description": "短剧解说旁白 + 字幕 + BGM",
    },
    "raw_mix": {
        "label": "原声混剪模式",
        "nick": "短剧混剪",
        "rewrite_mode": "original", "audio_policy": "keep_assets",
        "subtitle_mode": "none", "bgm_volume": 0.0,
        "asset_domain": "short_drama", "use_tts": False,
        "prefer_tag": "dialogue,conflict,reaction",
        "exclude_tag": "fitness,scenery,test",
        "strict_asset_quality": False,
        "hard_subtitle_policy": "keep", "motion_strength": "none",
        "description": "保留原素材人声，不添加字幕和BGM",
    },
    "marketing_mix": {
        "label": "营销混剪模式",
        "nick": "营销号",
        "rewrite_mode": "llm", "audio_policy": "duck_assets",
        "subtitle_mode": "generated", "subtitle_policy": "top_title", "bgm_volume": 0.12,
        "asset_domain": "", "use_tts": False,
        "prefer_tag": "close_up,product,broll,reaction",
        "exclude_tag": "scenery,test,low_quality",
        "strict_asset_quality": True,
        "hard_subtitle_policy": "cover", "motion_strength": "subtle",
        "description": "LLM生成营销文案 + 字幕 + 轻BGM",
    },
    "travel_scenery_mix": {
        "label": "文旅风景混剪模式",
        "nick": "文旅号",
        "rewrite_mode": "llm", "audio_policy": "mute_assets",
        "subtitle_mode": "generated", "subtitle_policy": "top_title", "bgm_volume": 0.18,
        "asset_domain": "scenery", "use_tts": False,
        "prefer_tag": "nature,city,landmark,food,broll",
        "exclude_tag": "short_drama,fitness,test,hard_subtitle,wrong_domain,low_quality",
        "strict_asset_quality": True,
        "hard_subtitle_policy": "reject", "motion_strength": "subtle",
        "fit_mode": "cover_crop_safe",
        "description": "沉浸式文旅风景 + 旅行种草字幕 + 轻BGM",
    },
}


def apply_mode(mode, overrides=None):
    """Apply a production mode preset, with optional overrides."""
    preset = dict(PRODUCTION_MODES.get(mode, {}))
    if not preset:
        return {}
    if preset.get("use_tts"):
        print("[WARN] TTS voiceover is not implemented yet. Output uses subtitles + BGM.")
    result = {k: v for k, v in preset.items() if k not in ("label", "description", "use_tts")}
    if overrides:
        for k, v in overrides.items():
            if v is not None and v != "" and v != 0.0 and v is not False:
                result[k] = v
    return result


def cmd_init(args):
    """初始化数据库"""
    from src.db import init_db
    from src.utils.logger import setup_logging
    setup_logging()
    init_db()
    print("[OK] 数据库初始化完成")


def cmd_crawl(args):
    """运行爬虫采集"""
    from src.utils.logger import setup_logging
    setup_logging()

    if args.platform == "xiaohongshu":
        if args.import_csv:
            # 降级方案：从CSV导入公开数据
            from src.crawler.dedup import import_from_csv
            result = import_from_csv(args.import_csv, platform="xiaohongshu")
            print(f"[OK] CSV导入完成: 新增 {result['new']}, 更新 {result['updated']}, 跳过 {result['skipped']}")
        else:
            # Playwright 实时采集
            try:
                from src.crawler.xiaohongshu import search_xiaohongshu
                from src.crawler.dedup import save_discoveries
                cookie = args.cookie or ""
                results = search_xiaohongshu(args.keyword, args.days, args.max_results, cookie)
                if results:
                    stats = save_discoveries(results)
                    print(f"[OK] 采集完成: 新增 {stats['new']}, 更新 {stats['updated']}, 跳过 {stats['skipped']}")
                else:
                    print("[WARN] 未采集到结果。请检查Cookie或尝试使用 --import-csv 导入公开数据")
            except ImportError as e:
                print(f"[ERROR] {e}")
                print("[TIP] 请安装: pip install playwright && playwright install chromium")
    else:
        print(f"[TODO] {args.platform} 爬虫尚未实现")


def cmd_assets_scan(args):
    """扫描本地素材目录"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.scanner import scan_directory
    dirs = [args.dir] if args.dir else None
    result = scan_directory(dirs)
    print(f"[OK] 素材扫描完成: 新增 {result['new']}, 跳过 {result['skipped']}")

def cmd_assets_search(args):
    """搜索相似素材"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.searcher import AssetSearcher
    searcher = AssetSearcher()
    results = searcher.search(args.query, top_k=args.top_k)
    for i, r in enumerate(results):
        print(f"  {i+1}. [{r['score']:.3f}] {r['file_path']}")

def cmd_assets_stats(args):
    """查看素材库统计"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.db import get_session
    from src.models import Asset
    s = get_session()
    total = s.query(Asset).count()
    # 按媒体类型统计
    by_type = {"video": 0, "image": 0, "audio": 0}
    for row in s.query(Asset.media_type, Asset.id).all():
        if row[0] in by_type:
            by_type[row[0]] += 1
    # 按来源统计
    by_source = {}
    for row in s.query(Asset.source).distinct():
        by_source[row[0]] = s.query(Asset).filter(Asset.source == row[0]).count()
    # 按场景分类
    by_scene = {}
    for row in s.query(Asset.scene_category).filter(Asset.scene_category != "").distinct():
        by_scene[row[0]] = s.query(Asset).filter(Asset.scene_category == row[0]).count()
    s.close()
    print(f"素材库总量: {total}")
    print(f"  视频: {by_type.get('video', 0)}")
    print(f"  图片: {by_type.get('image', 0)}")
    print(f"  音频: {by_type.get('audio', 0)}")
    if by_source:
        print(f"按来源: {by_source}")
    if by_scene:
        print(f"按场景: {by_scene}")

def cmd_assets_debug_match(args):
    """调试素材匹配 — 验证 search_similar 能否找到指定类型的素材"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.searcher import search_similar

    media_type = args.media_type or None
    asset_domain = getattr(args, 'asset_domain', '') or ''
    prefer_tag = getattr(args, 'prefer_tag', '') or ''
    exclude_tag = getattr(args, 'exclude_tag', '') or ''
    library = getattr(args, 'library', '') or ''
    strict_quality = getattr(args, 'strict_asset_quality', False) or False

    results, stats = search_similar(
        query=args.query,
        top_k=args.top_k,
        media_type=media_type,
        asset_domain=asset_domain,
        prefer_tag=prefer_tag,
        exclude_tag=exclude_tag,
        library_type=library,
        strict_quality=strict_quality,
        debug=True,
    )

    backend = stats.get("search_backend", results[0].get("search_backend", "KEYWORD_FALLBACK") if results else "NONE")

    # ── Header: query + params ──
    print(f"Debug-match: query='{args.query}'")
    print(f"  media_type={media_type}  asset_domain={asset_domain}  library={library}")
    print(f"  prefer_tag={prefer_tag or '(none)'}")
    print(f"  exclude_tag={exclude_tag or '(none)'}")
    print(f"  strict_asset_quality={strict_quality}")
    print(f"  top_k={args.top_k}")

    # ── Filter pipeline stats ──
    print(f"\n  Filter pipeline ({backend}):")
    total = stats.get("total_records", 0)
    print(f"    {'Total records in index':<40} {total}")
    _show_stat(stats, "filtered_by_media_type", "by media_type")
    _show_stat(stats, "filtered_by_library_path", "by library path (ref/rej/local)")
    _show_stat(stats, "filtered_by_library_tag", "by library_type tag")
    _show_stat(stats, "filtered_by_forbidden_cl", "by FORBIDDEN_CL (fitness/gym/...)")
    _show_stat(stats, "filtered_by_domain", f"by asset_domain ({asset_domain or 'none'})")
    _show_stat(stats, "filtered_by_exclude_domain", "by exclude_domain")
    _show_stat(stats, "filtered_by_exclude_tag", f"by exclude_tag ({exclude_tag or 'none'})")
    _show_stat(stats, "filtered_by_strict_quality", "by strict_asset_quality (flagged)")
    print(f"    {'---':->40}  ---")
    print(f"    {'clean_candidates':<40} {stats.get('clean_candidates', 0)}")
    print(f"    {'flagged_candidates':<40} {stats.get('flagged_candidates', 0)}")
    print(f"    {'scored (passed all filters)':<40} {stats.get('scored_all', 0)}")

    # Quality gate warnings
    if strict_quality and stats.get("filtered_by_strict_quality", 0) > 0:
        print(f"    [STRICT] excluded {stats['filtered_by_strict_quality']} flagged assets")
    pm = stats.get("prefer_tag_matched", -1)
    if pm >= 0:
        print(f"    prefer_tag matched: {pm}/{stats.get('scored_all', 0)} clean candidates")
    if stats.get("prefer_tag_fallback"):
        print(f"    prefer_tag soft-fallback: yes")
    print(f"    strict_required_tag: {stats.get('strict_required_tag', False)}")
    print(f"    fallback_allowed: {stats.get('fallback_allowed', 'N/A')}")
    if stats.get("returned_flagged"):
        print(f"    [WARN] returned_flagged: yes")
    else:
        print(f"    returned_flagged: no")

    print(f"    {'deduped (unique by file_path)':<40} {stats.get('deduped', 0)}")
    print(f"    {'FINAL result count':<40} {stats.get('result_count', len(results))}")

    if not results:
        print(f"\n  (no results -- all {total} records filtered out)")
        return

    # ── Results table ──
    print(f"\n{'rank':<5} {'score':<10} {'type':<7} {'full_path'}")
    print("-" * 100)
    for i, r in enumerate(results, 1):
        fpath = r['file_path']
        # Tag library path check result
        pn = fpath.replace("\\", "/").lower()
        lib_tag = ""
        if "/production/" in pn:
            lib_tag = " [production]"
        elif "/reference/" in pn:
            lib_tag = " [REFERENCE]"
        elif "/rejected/" in pn:
            lib_tag = " [REJECTED]"
        elif "/local/" in pn:
            lib_tag = " [local]"
        print(f"{i:<5} {r['score']:<10.4f} {r['media_type']:<7} {fpath}{lib_tag}")
        if r.get("frame_time"):
            print(f"      frame_time: {r['frame_time']:.1f}s")
        tags = r.get("tags", [])
        if tags:
            print(f"      tags: {tags[:8]}")
        visual_tags = r.get("visual_tags", [])
        if visual_tags:
            print(f"      visual_tags: {visual_tags}")
        quality_flags = r.get("quality_flags", [])
        if quality_flags:
            print(f"      quality_flags: {quality_flags}")
        # Explain why this result was NOT excluded by exclude_tag
        if exclude_tag:
            excl_set = {t.strip().lower() for t in exclude_tag.split(",") if t.strip()}
            tag_set = {t.lower() for t in tags}
            hit_excl = excl_set & tag_set
            if hit_excl:
                print(f"      [WARN] SHOULD HAVE BEEN EXCLUDED by exclude_tag: {hit_excl}")
            else:
                print(f"      [OK] exclude_tag check passed (no match in tags)")


def _show_stat(stats, key, label):
    """Helper: print a filter stat line if the key exists and is > 0."""
    val = stats.get(key, 0)
    if val > 0:
        print(f"    {label:<40} {val}")


def cmd_assets_lint(args):
    """检查素材库质量 — 混入检测、分辨率、时长等"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.db import get_session
    from src.models import Asset
    domain = getattr(args, 'asset_domain', '') or ''
    s = get_session()
    query = s.query(Asset)
    if domain:
        dp = {"short_drama": "short_drama", "fitness": "fitness", "scenery": "scenery"}.get(domain, domain)
        query = query.filter(Asset.file_path.like(f"%{dp}%"))
    assets = query.all()
    s.close()
    issues = []
    for a in assets:
        fp = a.file_path.replace("\\", "/").lower()
        fn = Path(a.file_path).stem.lower()
        # Check 1: mixed categories
        if domain == "short_drama":
            for bad in ["fitness", "gym", "train", "workout", "scenery", "test", "dscf", "example"]:
                if bad in fp or bad in fn:
                    issues.append(f"mixed-category [{bad}]: {Path(a.file_path).name}")
                    break
        # Check 2: landscape video
        if a.media_type == "video" and a.resolution:
            parts = a.resolution.split("x")
            if len(parts) == 2:
                try:
                    w, h = int(parts[0]), int(parts[1])
                    if w > h:
                        issues.append(f"landscape ({a.resolution}): {Path(a.file_path).name}")
                except ValueError:
                    pass
        # Check 3: too short
        if a.media_type == "video" and a.duration_sec < 3.0:
            issues.append(f"too-short ({a.duration_sec:.1f}s): {Path(a.file_path).name}")
        # Check 4: low resolution
        if a.media_type == "video" and a.resolution:
            parts = a.resolution.split("x")
            if len(parts) == 2:
                try:
                    w = int(parts[0])
                    if w < 720:
                        issues.append(f"low-res ({a.resolution}): {Path(a.file_path).name}")
                except ValueError:
                    pass
    print(f"Assets lint: domain={domain or 'all'} scanned={len(assets)}")
    # Phase 1.9.3: also check visual audit results
    audit_path = Path("assets/index/audit_visual.json")
    if audit_path.exists():
        import json
        audit = json.loads(audit_path.read_text("utf-8"))
        for f in audit.get("flagged", []):
            fp = f["file_path"]
            # Domain filter
            if domain and domain.lower() not in fp.lower():
                continue
            flags_str = ", ".join(f["quality_flags"])
            fn = Path(fp).name
            if "fitness" in flags_str or "gym" in flags_str or "workout" in flags_str or "training" in flags_str:
                issues.append(f"suspected wrong_domain fitness/gym: {fn} [flags={flags_str}]")
            if "hard_subtitle" in flags_str:
                issues.append(f"suspected hard_subtitle: {fn}")
            if "low_quality" in flags_str:
                issues.append(f"suspected low_quality: {fn}")
    if issues:
        print(f"  [WARN] {len(issues)} issue(s):")
        for iss in issues:
            print(f"    - {iss}")
    else:
        print(f"  [OK] No issues found.")


def cmd_assets_prune(args):
    """清理数据库中已不存在或被排除的素材记录"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.db import get_session
    from src.models import Asset
    from src.config import get_config
    from fnmatch import fnmatch as glob_match

    cfg = get_config()
    exclude_dirs = [str(Path(d).resolve()) for d in cfg.assets.get("exclude_dirs", [])]
    exclude_patterns = cfg.assets.get("exclude_patterns", [])

    session = get_session()
    all_assets = session.query(Asset).all()
    total = len(all_assets)
    deleted_missing = 0
    deleted_excluded = 0

    for asset in all_assets:
        asset_path = Path(asset.file_path)
        should_delete = False
        reason = ""

        if not asset_path.exists():
            should_delete = True
            reason = "missing"
        else:
            asset_str = str(asset_path.resolve())
            for ex_dir in exclude_dirs:
                if asset_str.startswith(ex_dir):
                    should_delete = True
                    reason = "excluded-dir"
                    break
            if not should_delete and exclude_patterns:
                for pat in exclude_patterns:
                    if glob_match(asset_path.name, pat):
                        should_delete = True
                        reason = "excluded-pattern"
                        break

        if should_delete:
            session.delete(asset)
            if reason.startswith("missing"):
                deleted_missing += 1
            else:
                deleted_excluded += 1

    session.commit()
    remaining = session.query(Asset).count()
    session.close()

    print(f"scanned assets:   {total}")
    print(f"deleted missing:  {deleted_missing}")
    print(f"deleted excluded: {deleted_excluded}")
    print(f"remaining:        {remaining}")


def cmd_analyze(args):
    """分析视频"""
    from src.utils.logger import setup_logging
    setup_logging()

    from src.analyzer.run import analyze_video
    report = analyze_video(
        args.input,
        output_dir=args.output,
        skip_whisper=args.fast,
        skip_demucs=args.fast,
    )
    # normalize: AnalysisReport dataclass → dict（兼容两种返回类型）
    if hasattr(report, 'to_dict'):
        report_dict = report.to_dict()
    elif isinstance(report, dict):
        report_dict = report
    else:
        report_dict = {}

    # Phase 2.4.3A.2: inject domain_assignment from CLI
    content_domain = getattr(args, 'content_domain', None) or None
    import pathlib as _pl

    # Find the saved report JSON
    vstem = _pl.Path(args.input).stem
    out_dir = _pl.Path(args.output or "outputs/reports")
    json_path = out_dir / f"{vstem}_report.json"
    json_path_str = str(json_path.resolve())

    if content_domain:
        da = {
            "domain": content_domain,
            "source": "user_declared",
            "evidence": [f"CLI --content-domain={content_domain}"],
            "confidence": 1.0,
        }
    else:
        da = {
            "domain": "unknown",
            "source": "rule_inferred",
            "evidence": ["viral_formula keyword match"],
            "confidence": 0.6,
        }

    # Patch saved JSON with domain_assignment
    import json as _json
    if json_path.exists():
        saved = _json.loads(json_path.read_text(encoding="utf-8"))
        saved["domain_assignment"] = da
        saved["content_domain"] = da["domain"]
        json_path.write_text(_json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")

    score = (
        report_dict.get("viral_factors", {}).get("overall_score")
        or report_dict.get("scores", {}).get("overall_score")
        or report_dict.get("viral_formula", {}).get("viral_score")
        or report_dict.get("overall_score")
        or 0
    )
    print(f"\n[OK] 分析完成！综合评分: {score}/100")
    print(f"JSON报告: {json_path_str}")
    report_files = report_dict.get("report_files", {})
    if report_files.get("html"):
        print(f"HTML报告: {report_files['html']}")
    if content_domain:
        print(f"内容领域: {content_domain} (user_declared)")


def cmd_rewrite(args):
    """智能洗稿重构"""
    from src.utils.logger import setup_logging; setup_logging()
    import json

    # 加载分析报告
    with open(args.analysis, "r", encoding="utf-8") as f:
        analysis = json.load(f)

    from src.rewriter.script_gen import generate_storyboard_from_report_dict
    nick = getattr(args, 'nick', '科技数码')
    style = getattr(args, 'style', '口语化')
    asset_domain = getattr(args, 'asset_domain', '') or ''
    # auto-detect domain from nick
    if not asset_domain:
        n = nick.lower()
        if "短剧" in n or "short" in n: asset_domain = "short_drama"
        elif "健身" in n or "训练" in n: asset_domain = "fitness"
        elif "风景" in n or "旅游" in n: asset_domain = "scenery"
    print(f"[INFO] 领域: {nick} | 风格: {style}" + (f" | 素材域: {asset_domain}" if asset_domain else ""))
    rewrite_mode = getattr(args, 'rewrite_mode', 'rule') or 'rule'
    prefer_tag = getattr(args, 'prefer_tag', '') or ''
    exclude_tag = getattr(args, 'exclude_tag', '') or ''
    hard_sub_policy = getattr(args, 'hard_subtitle_policy', '') or 'keep'
    storyboard = generate_storyboard_from_report_dict(
        analysis,
        nick=nick,
        style=style,
        use_asset_search=not args.no_assets,
        asset_domain=asset_domain,
        rewrite_mode=rewrite_mode,
        prefer_tag=prefer_tag,
        exclude_tag=exclude_tag,
        hard_subtitle_policy=hard_sub_policy,
    )

    from src.rewriter.storyboard import StoryboardRenderer
    renderer = StoryboardRenderer()
    files = renderer.save_all(storyboard, args.output or "new_video")

    print(f"\n[OK] 分镜表生成完成!")
    print(f"  标题: {storyboard.title}")
    print(f"  时长: {storyboard.duration_total_sec:.1f}s")
    print(f"  镜头数: {storyboard.shot_count}")
    print(f"  JSON: {files['json']}")
    print(f"  HTML: {files['html']}")


def cmd_edit(args):
    """视频合成"""
    from src.utils.logger import setup_logging; setup_logging()

    if getattr(args, 'engine', 'moviepy') == 'jianying':
        print("[INFO] 剪映引擎暂未接入 CLI，当前使用 moviepy 引擎")

    asset_domain = getattr(args, 'asset_domain', '') or ''
    audio_policy = getattr(args, 'audio_policy', 'mute_assets') or 'mute_assets'
    bgm_volume = getattr(args, 'bgm_volume', 0.0) or 0.0
    subtitle_mode = getattr(args, 'subtitle_mode', 'generated') or 'generated'
    subtitle_policy = getattr(args, 'subtitle_policy', 'auto') or 'auto'
    fit_mode = getattr(args, 'fit_mode', 'auto') or 'auto'
    transition_strength = getattr(args, 'transition_strength', 'normal') or 'normal'
    strict_quality = (getattr(args, 'strict_asset_quality', False) or False) and not (getattr(args, 'allow_flagged_assets', False) or False)
    voiceover_file = getattr(args, 'voiceover_file', '') or ''
    hard_sub_policy = getattr(args, 'hard_subtitle_policy', '') or ''
    motion_strength = getattr(args, 'motion_strength', '') or ''

    from src.editor.pipeline import edit_from_storyboard
    result = edit_from_storyboard(
        args.storyboard,
        output_dir=args.output or None,
        dry_run=args.dry_run,
        preview=args.preview,
        use_assets=args.use_assets,
        asset_domain=asset_domain,
        audio_policy=audio_policy,
        bgm_volume=bgm_volume,
        subtitle_mode=subtitle_mode,
        subtitle_policy=subtitle_policy,
        fit_mode=fit_mode,
        transition_strength=transition_strength,
        strict_quality=strict_quality,
        voiceover_file=voiceover_file,
        hard_subtitle_policy=hard_sub_policy,
        motion_strength=motion_strength,
        quality_profile=getattr(args, 'quality_profile', 'quick_preview') or 'quick_preview',
        allow_placeholders=getattr(args, 'allow_placeholders', False) or False,
    )
    if result.get("blocked"):
        print(f"\n[BLOCKED] 素材不足，已阻止生成占位视频")
        print(f"  覆盖率: {result.get('asset_ok',0)}/{result.get('asset_total',0)}")
        for w in result.get("warnings", []):
            print(f"  - {w}")
        sys.exit(1)
    elif result.get("output_path"):
        print(f"\n[OK] 视频合成完成!")
        print(f"  输出: {result['output_path']}")
        print(f"  时长: {result['duration_sec']:.1f}s")
        print(f"  大小: {result['file_size_mb']:.1f}MB")
    elif result.get("jianying_draft"):
        print(f"\n[OK] 剪映草稿已生成: {result['jianying_draft']}")
        print("[TIP] 请用剪映桌面版打开此草稿手动导出")


def cmd_publish(args):
    """发布视频到平台（Mock）"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.db import get_session, init_db
    from src.models import PublishLog  # GeneratedVideo 已移除（模型中不存在）

    init_db()

    if args.platform == "xiaohongshu":
        from src.publisher.xhs_api import XHSPublisher
        publisher = XHSPublisher()
        publisher.authenticate()
        result = publisher.publish_note(
            title=args.title,
            content=args.content or args.title,
            video_path=args.video,
            tags=args.tags.split(",") if args.tags else [],
            is_video=True,
        )
        post_id = result.note_id
    elif args.platform == "douyin":
        from src.publisher.douyin_api import DouyinPublisher
        publisher = DouyinPublisher()
        publisher.authenticate()
        upload = publisher.upload_video(args.video, title=args.title, tags=args.tags.split(",") if args.tags else [])
        if upload.success:
            pub = publisher.publish(upload.post_id, title=args.title, tags=args.tags.split(",") if args.tags else [])
            post_id = pub.post_id
        else:
            print(f"[ERROR] 上传失败: {upload.message}")
            return
    else:
        print(f"[ERROR] 不支持的平台: {args.platform}")
        return

    # 写入数据库
    session = get_session()
    log = PublishLog(
        video_id=None,
        platform=args.platform,
        post_url=post_id,             # 模型无 platform_post_id，用 post_url 存储
        status="published",
        publish_time=datetime.now(),  # 模型字段名为 publish_time
    )
    session.add(log)
    session.commit()
    session.close()

    print(f"[OK] 发布成功! ({args.platform})")
    print(f"  帖子ID: {post_id}")
    print(f"  标题: {args.title}")


def cmd_monitor(args):
    """拉取表现数据并生成报告"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.publisher.monitor import PerformanceMonitor

    monitor = PerformanceMonitor()
    results = monitor.fetch_all()
    print(f"[OK] 数据拉取完成: {len(results)} 条")

    if args.report:
        report = monitor.generate_report()
        summary = report.get("summary", {})
        print(f"\n=== 表现报告 ===")
        print(f"  总帖子数: {summary.get('total_posts', 0)}")
        print(f"  总播放量: {summary.get('total_plays', 0)}")
        print(f"  总点赞数: {summary.get('total_likes', 0)}")
        print(f"  平均互动率: {summary.get('avg_interaction_rate', 0)}")

        if args.radar:
            radar_path = args.radar if isinstance(args.radar, str) else "outputs/radar.html"
            monitor.generate_radar_html(radar_path)
            print(f"  雷达图: {radar_path}")


def cmd_ad(args):
    """广告投放管理"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.publisher.ad_api import AdManager
    from src.publisher.analytics import AdAnalytics

    manager = AdManager()

    if args.action == "create":
        result = manager.create_campaign(
            post_id=args.post_id,
            platform=args.platform,
            budget_daily=args.budget,
            bid_amount=args.bid,
            target=args.target,
            duration_days=args.days,
        )
        print(f"[OK] 广告计划已创建")
        print(f"  ID: {result['campaign_id']}")
        print(f"  日预算: {result['budget_daily']}元")
        print(f"  出价: {result['bid_amount']}元")

    elif args.action == "start":
        result = manager.start_campaign(args.campaign_id)
        print(f"[OK] 投放已启动" if "error" not in result else f"[ERROR] {result['error']}")

    elif args.action == "stop":
        result = manager.stop_campaign(args.campaign_id)
        print(f"[OK] 投放已停止" if "error" not in result else f"[ERROR] {result['error']}")

    elif args.action == "pause":
        result = manager.pause_campaign(args.campaign_id)
        print(f"[OK] 投放已暂停" if "error" not in result else f"[ERROR] {result['error']}")

    elif args.action == "stats":
        stats = manager.get_campaign_stats(args.campaign_id)
        if "error" in stats:
            print(f"[ERROR] {stats['error']}")
        else:
            print(f"=== 广告计划 {args.campaign_id} ===")
            print(f"  状态: {stats['status']}")
            print(f"  消耗: {stats['spend']}元")
            print(f"  曝光: {stats['impressions']}")
            print(f"  点击: {stats['clicks']}")
            print(f"  ROI: {stats['roi']}")
            print(f"  CPM: {stats['cpm']}元")
            print(f"  CPC: {stats['cpc']}元")

    elif args.action == "analyze":
        analytics = AdAnalytics()
        roi_list = analytics.analyze_roi()
        if roi_list:
            print(f"=== ROI分析 ({len(roi_list)}个计划) ===")
            for r in roi_list:
                print(f"  {r['campaign_id'][:16]}... | 消耗={r['spend']}元 | ROI={r['roi']} | {r['grade']}")
        else:
            print("[INFO] 暂无投放数据")

        ranked = analytics.rank_content(platform=args.platform)
        if ranked:
            print(f"\n=== 内容排名 Top5 ===")
            for i, r in enumerate(ranked[:5]):
                print(f"  {i+1}. [{r['platform']}] 得分={r['total_score']} | 播放={r['plays']} | {r['suggestion']}")

        if args.budget_plan:
            plan = analytics.suggest_budget(total_budget=args.budget_plan, platform=args.platform)
            print(f"\n=== 预算分配建议 ({plan['platform']}, 总预算={plan['total_budget']}元) ===")
            top = plan.get("top_performers", {})
            print(f"  头部内容 ({top.get('count', 0)}篇): {top.get('budget', 0)}元")
            mid = plan.get("mid_performers", {})
            print(f"  腰部内容 ({mid.get('count', 0)}篇): {mid.get('budget', 0)}元")
            newc = plan.get("new_content_test", {})
            print(f"  新内容测试 ({newc.get('count', 0)}篇): {newc.get('budget', 0)}元")
        analytics.close()

    elif args.action == "suggest":
        result = manager.suggest_bid(platform=args.platform, target=args.target or "engagement")
        print(f"=== 出价建议 ({result['platform']}) ===")
        print(f"  目标: {result['target']}")
        print(f"  建议出价: {result['suggested_bid']}元")
        print(f"  出价区间: {result['bid_range']}")
        print(f"  置信度: {result['confidence']}")
        print(f"  说明: {result['note']}")

    manager.close()


def cmd_storyboard_lint(args):
    """检查分镜表质量 — asset, domain, subtitle, diversity"""
    import json, re
    sb_path = Path(args.storyboard)
    if not sb_path.exists():
        print(f"[ERROR] Storyboard not found: {sb_path}"); return
    data = json.loads(sb_path.read_text("utf-8"))
    issues = []
    shots = data.get("storyboard", [])
    domain = data.get("asset_domain", "")
    # 1. Missing asset_path
    missing = [s for s in shots if not s.get("asset_path")]
    if missing: issues.append(f"missing asset_path: {len(missing)} shots")
    # 2. Invalid asset_path
    invalid = [s for s in shots if s.get("asset_path") and not Path(s.get("asset_path")).exists()]
    if invalid: issues.append(f"invalid asset_path: {len(invalid)} shots")
    # 3. Domain mismatch
    if domain:
        domain_key = domain
        mismatched = [s for s in shots if s.get("asset_path") and domain_key not in s["asset_path"].replace("\\\\", "/")]
        if mismatched: issues.append(f"domain mismatch ({domain}): {len(mismatched)} shots")
    # 4. Subtitle too long
    long_sub = [s for s in shots if len(s.get("display_subtitle", s.get("subtitle_text", ""))) > 16]
    if long_sub: issues.append(f"display_subtitle >16 chars: {len(long_sub)} shots")
    # 5. Duplicate assets
    paths = [s.get("asset_path","") for s in shots if s.get("asset_path")]
    dupes = [p for p in set(paths) if paths.count(p) > 1]
    if dupes: issues.append(f"duplicate asset_path: {len(dupes)} files reused")
    # 6. No BGM
    if not data.get("global_bgm"): issues.append("no global_bgm")
    # 7. No SFX
    sfx_count = sum(1 for s in shots if s.get("audio",{}).get("sfx"))
    if sfx_count == 0: issues.append("no SFX on any shot")
    # 8. No transition_out
    no_trans = sum(1 for s in shots if s.get("transition_out","cut") == "cut")
    if no_trans == len(shots): issues.append("no transition_out (all cut)")
    # 9. No motion_effect
    no_motion = sum(1 for s in shots if s.get("motion_effect","none") == "none")
    if no_motion == len(shots): issues.append("no motion_effect (all none)")
    # Phase 2.1.1: traditional Chinese detection
    from src.utils.text_normalize import has_traditional
    trad_count = 0
    for s in shots:
        for field in ("display_subtitle", "subtitle_text", "narration_text", "overlay_text"):
            if has_traditional(s.get(field, "")):
                trad_count += 1; break
    if trad_count > 0: issues.append(f"traditional Chinese chars: {trad_count} shots")
    # Phase 2.1.1: hard_subtitle asset count
    hs_count = sum(1 for s in shots if "hard_subtitle" in str(s.get("quality_flags", [])))
    print(f"  hard_subtitle assets: {hs_count}/{len(shots)}")
    # Phase 2.1.3: commentary mode checks
    subtitle_mode = data.get("subtitle_mode", data.get("_subtitle_mode", ""))
    audio_policy = data.get("audio_policy", data.get("_audio_policy", ""))
    is_commentary = subtitle_mode == "generated" or audio_policy == "voiceover"
    if is_commentary and hs_count > 0:
        issues.append(f"ERROR: commentary mode with {hs_count} hard_subtitle assets")
    # close_up + cover_crop check
    for s in shots:
        if s.get("shot_type") == "close_up" and s.get("fit_mode", "").startswith("cover_crop"):
            sw = s.get("source_width", 0)
            sh = s.get("source_height", 0)
            if sw > 0 and sh > 0:
                src_asp = sw / max(sh, 1)
                tgt_asp = 480 / 854
                if abs(src_asp - tgt_asp) > 0.3:
                    issues.append(f"WARN: close_up shot#{s.get('shot_id','?')} aspect mismatch ({src_asp:.2f} vs {tgt_asp:.2f})")
    # subtitle_mode none but display_subtitle present
    if subtitle_mode == "none":
        has_sub = any(s.get("display_subtitle", "") for s in shots)
        if has_sub:
            issues.append("ERROR: subtitle_mode=none but display_subtitle present")
    # Phase 2.3.4: physical segment quality checks
    from src.rewriter.asset_query import _canonical_segment_key, _has_overlap
    seg_data = []
    for s in shots:
        ap = s.get("asset_path", "")
        if not ap:
            continue
        start = s.get("asset_start_sec", 0)
        end = s.get("asset_end_sec", 0)
        if start < end:
            parent_key = str(Path(ap).resolve()).replace("\\", "/")
            seg_data.append((parent_key, start, end, s.get("shot_id", "?"), s))
    # Check duplicates
    seg_keys = [_canonical_segment_key(p, s, e) for p, s, e, _, _ in seg_data]
    if len(seg_keys) != len(set(seg_keys)):
        issues.append("duplicate physical segment detected")
    # Check overlaps
    overlap_count = 0
    for i in range(len(seg_data)):
        for j in range(i + 1, len(seg_data)):
            if _has_overlap(seg_data[i][0], seg_data[i][1], seg_data[i][2],
                           [(seg_data[j][0], seg_data[j][1], seg_data[j][2])], threshold=0.6):
                overlap_count += 1
    if overlap_count > 0:
        issues.append(f"overlapping segment pairs: {overlap_count}")
    # Check duration
    short_segs = 0
    for _, start, end, sid, s in seg_data:
        avail = end - start
        shot_dur = s.get("duration_sec", 0)
        if avail < shot_dur - 0.2:
            short_segs += 1
            issues.append(f"shot#{sid}: asset segment shorter than shot duration ({avail:.1f}s < {shot_dur:.1f}s)")
    if short_segs > 0:
        issues.append(f"asset segment shorter than shot duration: {short_segs} shots")

    print(f"Storyboard lint: {sb_path.name}")
    print(f"  shots: {len(shots)}")
    print(f"  asset_domain: {domain or '(not set)'}")
    print(f"  global_bgm: {'yes' if data.get('global_bgm') else 'MISSING'}")
    if issues:
        print(f"  [WARN] {len(issues)} issue(s):")
        for iss in issues:
            print(f"    - {iss}")
    else:
        print(f"  [OK] No issues found.")
    # Summary stats
    print(f"  unique assets: {len(set(s.get('asset_path','') for s in shots if s.get('asset_path')))}")
    print(f"  transitions set: {sum(1 for s in shots if s.get('transition_out','cut')!='cut')}/{len(shots)}")
    print(f"  motion set: {sum(1 for s in shots if s.get('motion_effect','none')!='none')}/{len(shots)}")
    print(f"  sfx set: {sfx_count}/{len(shots)}")


def cmd_storyboard_inspect(args):
    """查看分镜表详情 — shot_id, asset, subclip, audio"""
    import json
    sb_path = Path(args.storyboard)
    if not sb_path.exists():
        print(f"[ERROR] Storyboard not found: {sb_path}")
        return
    data = json.loads(sb_path.read_text("utf-8"))
    print(f"Title: {data.get('title', '?')}")
    print(f"Shots: {data.get('shot_count', 0)}")
    print(f"Duration: {data.get('duration_total_sec', 0):.1f}s")
    gbgm = data.get("global_bgm", "")
    print(f"Global BGM: {Path(gbgm).name if gbgm else '(none)'}")
    print()
    print(f"{'#':<4} {'dur':<5} {'type':<12} {'asset':<22} {'trans_out':<12} {'motion':<16} {'sub':<4} {'sfx':<22}")
    print("-" * 120)
    unique_assets = set()
    for s in data.get("storyboard", []):
        sid = s.get("shot_id", "?")
        dur = s.get("duration_sec", 0)
        stype = s.get("shot_type", "?")
        ap = s.get("asset_path", "")
        afile = Path(ap).name if ap else "(none)"
        trans = s.get("transition_out", s.get("transition", "cut"))
        motion = s.get("motion_effect", "none")
        sub = "yes" if s.get("subtitle_text", s.get("subtitle", "")) else "no"
        audio = s.get("audio", {})
        sfx_name = Path(audio.get("sfx", "")).name if audio.get("sfx") else "-"
        start = s.get("asset_start_sec", 0)
        end = s.get("asset_end_sec", 0)
        if start > 0:
            afile += f" [{start:.1f}-{end:.1f}s]"
        if ap:
            unique_assets.add(ap)
        print(f"{sid:<4} {dur:<5.1f} {stype:<12} {afile:<22} {trans:<12} {motion:<16} {sub:<4} {sfx_name:<22}")
    # Phase 2.2: clip-level info
    clip_shots = [s for s in data.get("storyboard", []) if s.get("clip_id")]
    if clip_shots:
        print(f"\nClip-level retrieval ({len(clip_shots)}/{len(data.get('storyboard',[]))} shots):")
        for s in clip_shots:
            cid = s.get("clip_id", "?")
            start = s.get("asset_start_sec", 0)
            end = s.get("asset_end_sec", 0)
            backend = s.get("retrieval_backend", "?")
            vtags = s.get("visual_tags", s.get("tags", []))
            avail_dur = end - start if end > start else 0
            shot_dur = s.get("duration_sec", 0)
            dur_flag = "PASS" if avail_dur >= shot_dur - 0.2 else "FAIL"
            print(f"  Shot#{s.get('shot_id','?')}: clip={cid} range={start:.1f}-{end:.1f}s "
                  f"available={avail_dur:.1f}s required={shot_dur:.1f}s duration_check={dur_flag} "
                  f"backend={backend} tags={vtags[:5]}")

    # Phase 2.3.4: physical segment dedup analysis
    from src.rewriter.asset_query import _canonical_segment_key, _has_overlap
    segment_keys = []
    segments = []
    for s in data.get("storyboard", []):
        ap = s.get("asset_path", "")
        if not ap:
            continue
        start = s.get("asset_start_sec", 0)
        end = s.get("asset_end_sec", 0)
        if start < end:
            from pathlib import Path as Pth2
            parent_key = str(Pth2(ap).resolve()).replace("\\\\", "/")
            sk = _canonical_segment_key(parent_key, start, end)
            segment_keys.append(sk)
            segments.append((parent_key, start, end, s.get("shot_id", "?")))

    unique_segment_keys = set(segment_keys)
    dup_physical = len(segment_keys) - len(unique_segment_keys)
    # Count overlapping pairs
    overlap_pairs = 0
    for i in range(len(segments)):
        for j in range(i + 1, len(segments)):
            if _has_overlap(segments[i][0], segments[i][1], segments[i][2],
                           [(segments[j][0], segments[j][1], segments[j][2])], threshold=0.6):
                overlap_pairs += 1
    # Count unique parent videos
    unique_parents = len(set(s[0] for s in segments))

    print(f"\nUnique video assets: {len(unique_assets)}")
    print(f"Unique parent videos: {unique_parents}")
    print(f"Unique physical segments: {len(unique_segment_keys)}")
    print(f"Duplicate physical segments: {dup_physical}")
    print(f"Overlapping segment pairs: {overlap_pairs}")
    print(f"Shots with transition_out: {sum(1 for s in data.get('storyboard', []) if s.get('transition_out', 'cut') != 'cut')}")
    print(f"Shots with motion_effect: {sum(1 for s in data.get('storyboard', []) if s.get('motion_effect', 'none') != 'none')}")
    print(f"Shots with SFX: {sum(1 for s in data.get('storyboard', []) if s.get('audio', {}).get('sfx', ''))}")
    print(f"Shots with clip_id: {len(clip_shots)}")
    print(f"Shots with retrieval_backend=CLIP_SLICE_INDEX: {sum(1 for s in data.get('storyboard',[]) if s.get('retrieval_backend','')=='CLIP_SLICE_INDEX')}")
    # Phase 2.2.2: coverage stats
    unique_clips = len(set(s.get("clip_id","") for s in data.get("storyboard",[]) if s.get("clip_id")))
    missing_shots = sum(1 for s in data.get("storyboard",[]) if not s.get("asset_path"))
    total_shots = len(data.get("storyboard",[]))
    print(f"Unique clip ids: {unique_clips}")
    print(f"Missing shots: {missing_shots}/{total_shots}")
    print(f"Clip coverage: {total_shots - missing_shots}/{total_shots}")
    for s in data.get("storyboard", []):
        if s.get("asset_reason"):
            print(f"  Shot#{s.get('shot_id','?')}: reason={s['asset_reason']}")


def cmd_video_probe(args):
    """查看视频文件信息 — duration, resolution, fps, audio

    Exit codes:
      0 — valid video, successfully probed
      1 — file not found, cannot open, or corrupted (moov atom missing, etc.)
    """
    from pathlib import Path
    vp = Path(args.input)
    if not vp.exists():
        print(f"[ERROR] Video not found: {vp}")
        sys.exit(1)

    openable = False
    probed_ok = False

    try:
        import cv2
        cap = cv2.VideoCapture(str(vp))
        if not cap.isOpened():
            print(f"[ERROR] Cannot open video (possibly corrupted or moov atom missing): {vp}")
            sys.exit(1)
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        dur = frames / fps if fps > 0 else 0
        cap.release()
        if w <= 0 or h <= 0:
            print(f"[ERROR] Invalid video dimensions: {w}x{h} — file may be corrupted")
            sys.exit(1)
        if frames <= 0:
            print(f"[ERROR] No frames in video — file may be corrupted or empty")
            sys.exit(1)
        openable = True
        print(f"  File:       {vp}")
        print(f"  Duration:   {dur:.1f}s ({frames:.0f} frames)")
        print(f"  Resolution: {w}x{h}")
        print(f"  FPS:        {fps:.1f}")
        probed_ok = True
    except SystemExit:
        raise
    except Exception as e:
        print(f"[ERROR] OpenCV probe failed: {e}")
        sys.exit(1)

    # Try moviepy for audio info
    try:
        from moviepy.editor import VideoFileClip
        clip = VideoFileClip(str(vp))
        has_audio = clip.audio is not None
        print(f"  Has audio:  {'yes' if has_audio else 'no'}")
        if has_audio and clip.audio:
            print(f"  Audio dur:  {clip.audio.duration:.1f}s" if clip.audio.duration else "  Audio dur:  N/A")
        clip.close()
    except Exception as e:
        print(f"  Audio probe: N/A ({e})")

    # File size
    size_mb = vp.stat().st_size / (1024 * 1024) if vp.exists() else 0
    print(f"  File size:  {size_mb:.1f} MB")

    if not probed_ok:
        print(f"[ERROR] Video probe incomplete for: {vp}")
        sys.exit(1)
    # Success: ExitCode=0 (default)


def cmd_tts_synth(args):
    """TTS 语音合成 — 从 storyboard JSON 生成旁白音轨"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.voiceover.tts import synth_storyboard
    result = synth_storyboard(
        storyboard_path=args.storyboard,
        output_path=getattr(args, 'output', '') or '',
        voice=getattr(args, 'voice', 'zh-CN-XiaoxiaoNeural') or 'zh-CN-XiaoxiaoNeural',
    )
    if result:
        print(f"[OK] Voiceover saved: {result}")
    else:
        print("[ERROR] TTS generation failed. Install: pip install edge-tts")
        print("[TIP]  Or use --voiceover-file with a pre-recorded mp3.")


def cmd_assets_classify(args):
    """自动分类素材 — 根据路径/分辨率/时长给出分类建议"""
    from pathlib import Path
    scan_dir = Path(args.dir)
    if not scan_dir.exists():
        print(f"[ERROR] Directory not found: {scan_dir}"); return
    target = args.target
    suggestions = []
    for f in scan_dir.rglob("*"):
        if not f.is_file(): continue
        ext = f.suffix.lower()
        if ext not in (".mp4",".mov",".avi",".mkv",".webm",".jpg",".jpeg",".png",".mp3",".wav"): continue
        fp = str(f)
        fn = f.stem.lower()
        cat = "unknown"; reason = ""
        # Heuristic classification
        if "fitness" in fp or "gym" in fp or "train" in fp or "workout" in fp:
            cat = "fitness"; reason = "path/filename keyword match"
        elif "scenery" in fp or "风景" in fp or "旅游" in fp:
            cat = "scenery"; reason = "path/filename keyword match"
        elif "short_drama" in fp or "短剧" in fp:
            if "dialogue" in fp or "对话" in fp: cat = "short_drama/dialogue"
            elif "conflict" in fp or "冲突" in fp: cat = "short_drama/conflict"
            elif "reaction" in fp or "反应" in fp: cat = "short_drama/reaction"
            else: cat = "short_drama/broll"
            reason = "path keyword match"
        elif ext in (".jpg",".jpeg",".png"):
            cat = "scenery" if "风景" in fp or "background" in fp else "scenery"
            reason = "image default"
        elif ext in (".mp3",".wav"):
            cat = "bgm" if "bgm" in fp else "sfx"
            reason = "audio type"
        elif "dscf" in fn or "example" in fn or "test_" in fn:
            cat = "rejected/test"; reason = "test/example filename"
        else:
            cat = "short_drama/broll"; reason = "default"
        # Check resolution for rejection
        try:
            import cv2; cap = cv2.VideoCapture(f)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            if w < 720: cat = "rejected/low_quality"; reason = f"low resolution ({w}x{h})"
        except Exception: pass
        target_dir = f"assets/{target}/{cat}" if cat.startswith("rejected") else f"assets/{target}/{cat}"
        suggestions.append({"source": fp, "category": cat, "target_dir": target_dir, "reason": reason})
    print(f"Classification suggestions ({len(suggestions)} files):")
    for s in suggestions:
        print(f"  {Path(s['source']).name:30s} -> {s['category']:25s} ({s['reason']})")
    if args.apply:
        import shutil
        for s in suggestions:
            dest = Path(s["target_dir"]); dest.mkdir(parents=True, exist_ok=True)
            shutil.move(s["source"], str(dest / Path(s["source"]).name))
        print(f"\n[OK] Moved {len(suggestions)} files.")


def cmd_assets_reset(args):
    """清空素材表和索引缓存（不删文件）"""
    from src.db import get_session
    from src.models import Asset
    s = get_session()
    count = s.query(Asset).count()
    s.query(Asset).delete()
    s.commit()
    s.close()
    import os as _os
    removed = []
    for idx_file in ["assets/index/clip_index.json", "assets/index/asset_manifest.json", "assets/index/asset_tags.json"]:
        p = Path(idx_file)
        if p.exists():
            _os.remove(str(p))
            removed.append(idx_file)
    print(f"deleted asset rows: {count}")
    print(f"removed index files: {len(removed)}")
    for r in removed: print(f"  {r}")


def cmd_assets_index(args):
    """为素材生成CLIP嵌入（DB + JSON sidecar）"""
    from src.assets.indexer import AssetIndexer, build_clip_index
    from src.db import get_session
    from src.models import Asset
    import pickle
    library = getattr(args, 'library', 'production') or 'production'
    media = args.media_type if args.media_type != 'all' else 'video'
    indexer = AssetIndexer()
    s = get_session()
    q = s.query(Asset).filter(Asset.media_type == media, Asset.clip_embedding.is_(None))
    assets = q.limit(args.limit).all()
    s.close()
    indexed = 0
    if assets:
        for a in assets:
            try:
                fp = Path(a.file_path)
                if not fp.exists(): continue
                if a.media_type == "video":
                    emb = indexer.encode_video_frame(fp, time_sec=2.0)
                elif a.media_type == "image":
                    emb = indexer.encode_image(fp)
                else: continue
                if emb is not None:
                    s2 = get_session()
                    db_a = s2.query(Asset).filter(Asset.id == a.id).first()
                    if db_a:
                        db_a.clip_embedding = pickle.dumps(emb)
                        s2.commit()
                    s2.close()
                    indexed += 1
            except Exception as e:
                pass
    result = build_clip_index(library_type=library if library != 'all' else '', media_type=media, limit=args.limit)
    print(f"Search index backend: CLIP")
    print(f"videos indexed: {result['videos']}")
    print(f"frames indexed: {result['frames']}")
    print(f"index path: {result['path']}")


def cmd_assets_migrate(args):
    """迁移素材到 Asset OS 目录结构"""
    import shutil
    from_dir = Path(args.from_dir)
    to_lib = args.to_library
    do_apply = args.apply
    mode = args.mode
    if not from_dir.exists():
        print(f"[ERROR] Source directory not found: {from_dir}"); return
    files = list(from_dir.rglob("*"))
    files = [f for f in files if f.is_file() and f.suffix.lower() in
             (".mp4",".mov",".avi",".mkv",".webm",".jpg",".jpeg",".png",".mp3",".wav")]
    actions = []
    for f in files:
        fp = str(f).replace("\\", "/")
        fn = f.stem.lower()
        cat = "short_drama/broll"
        if "fitness" in fp or "gym" in fp or "train" in fp or "workout" in fp:
            cat = "fitness"
        elif "scenery" in fp or "风景" in fp or "旅游" in fp:
            cat = "scenery"
        elif "short_drama" in fp or "短剧" in fp:
            if "dialogue" in fp or "对话" in fp: cat = "short_drama/dialogue"
            elif "conflict" in fp or "冲突" in fp: cat = "short_drama/conflict"
            elif "reaction" in fp or "反应" in fp: cat = "short_drama/reaction"
            else: cat = "short_drama/broll"
        if "dscf" in fn or "example" in fn or "test_" in fn:
            cat = "test"
            is_rejected = True
        else:
            is_rejected = False
        if f.suffix in (".mp3",".wav"):
            cat = "bgm" if "bgm" in fp else "sfx"
        # Phase 1.8.1: rejected categories go to assets/rejected/, not production
        if is_rejected or cat.startswith("rejected") or cat in ("low_quality", "watermarked", "wrong_domain", "test"):
            dest_dir = Path(f"assets/rejected/{cat}")
        elif f.suffix in (".mp3",".wav"):
            dest_dir = Path(f"assets/{cat}")
        else:
            dest_dir = Path(f"assets/{to_lib}/{cat}")
        dest = dest_dir / f.name
        actions.append({"src": f, "dst": dest, "cat": cat})
    print(f"Migration plan ({len(actions)} files) -> library={to_lib}:")
    for a in actions:
        print(f"  {a['src'].name:35s} -> {a['cat']}")
    if do_apply:
        copied = 0; skipped = 0
        for a in actions:
            a["dst"].parent.mkdir(parents=True, exist_ok=True)
            if not a["dst"].exists():
                if mode == "move": shutil.move(str(a["src"]), str(a["dst"]))
                else: shutil.copy2(str(a["src"]), str(a["dst"]))
                copied += 1
            else: skipped += 1
        print(f"\n[OK] {mode}d {copied}, skipped {skipped}")
    else:
        print(f"\n[Dry-run] Add --apply to execute.")


def cmd_assets_manifest(args):
    """导出素材清单JSON"""
    from src.assets.manifest import write_asset_manifest
    result = write_asset_manifest()
    print(f"[OK] Manifest written: {result['path']} ({result['total']} assets)")


def cmd_assets_audit_visual(args):
    """CLIP视觉质量审计 — 检测素材库中的 domain/label/quality 问题"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.searcher import audit_visual_assets
    library = getattr(args, 'library', 'production') or 'production'
    domain = getattr(args, 'asset_domain', '') or ''
    apply_flag = getattr(args, 'apply', False)
    result = audit_visual_assets(library_type=library, asset_domain=domain, apply=apply_flag)
    if "error" in result:
        print(f"[ERROR] {result['error']}")
        return
    print(f"Visual audit: {result['total_audited']} audited, {result['flagged_count']} flagged")
    if result.get("flagged"):
        for f in result["flagged"]:
            fn = Path(f["file_path"]).name
            flags_str = ", ".join(f["quality_flags"])
            print(f"  [FLAG] {fn}  ->  {flags_str}  (score={f['visual_score']:.3f})")
    else:
        print("  All assets passed visual audit.")
    print(f"  Audit file: assets/index/audit_visual.json")
    if apply_flag:
        print(f"  [OK] Audit results applied to index.")


def cmd_assets_reject(args):
    """手动拒绝/拉黑素材 — 标记 wrong_domain 并移出 production"""
    from src.utils.logger import setup_logging; setup_logging()
    import json, shutil
    rp = Path(args.path)
    if not rp.exists():
        print(f"[ERROR] File not found: {rp}")
        return
    reason = getattr(args, 'reason', 'wrong_domain') or 'wrong_domain'

    # 1. Move file to rejected/wrong_domain
    reject_dir = Path(f"assets/rejected/{reason}")
    reject_dir.mkdir(parents=True, exist_ok=True)
    dest = reject_dir / rp.name
    if rp.parent.resolve() != reject_dir.resolve():
        shutil.move(str(rp), str(dest))
        print(f"[1/3] Moved: {rp.name} -> assets/rejected/{reason}/")

    # 2. Remove from clip_index.json
    ip = Path("assets/index/clip_index.json")
    if ip.exists():
        idx = json.loads(ip.read_text("utf-8"))
        old_len = len(idx.get("records", []))
        fp_norm = str(rp).replace("\\", "/").lower()
        idx["records"] = [r for r in idx.get("records", [])
                          if r.get("asset_path", "").replace("\\", "/").lower() != fp_norm]
        if len(idx["records"]) < old_len:
            ip.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[2/3] Removed from clip_index.json ({old_len} -> {len(idx['records'])} records)")

    # 3. Mark in DB
    try:
        from src.db import get_session
        from src.models import Asset
        s = get_session()
        asset = s.query(Asset).filter(Asset.file_path == str(rp)).first()
        if asset:
            tags = list(asset.tags or [])
            tags.append(f"rejected:{reason}")
            asset.tags = tags
            asset.file_path = str(dest)  # update to new path
            s.commit()
            print(f"[3/3] DB updated: tags += rejected:{reason}")
        s.close()
    except Exception as e:
        print(f"[3/3] DB update skipped: {e}")

    print(f"[OK] Asset rejected: {dest} (reason={reason})")


def cmd_assets_slice(args):
    """视频切片+CLIP分析+clip索引"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.clip_analyzer import analyze_and_index_clips
    clips = analyze_and_index_clips(args.video, clip_duration=args.clip_duration)
    if clips:
        print(f"\n[OK] Sliced {len(clips)} clips from {Path(args.video).name}:")
        for c in clips:
            print(f"  {c['clip_id']}: {c['start_time']:.1f}s-{c['end_time']:.1f}s "
                  f"({c.get('shot_type','?')}, {', '.join(c.get('visual_tags',[])[:4])})")
        print(f"\n  Clip index: assets/index/clip_index.json")
    else:
        print("[ERROR] No clips generated.")


def cmd_assets_slice_batch(args):
    """批量切片"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.clip_analyzer import slice_batch
    stats = slice_batch(library=args.library, domain=args.domain,
                        clip_duration=args.clip_duration, overlap=args.overlap)
    print(f"\nslice_batch: {stats.get('parent_videos',0)} videos, "
          f"{stats.get('clips_created',0)} clips created, "
          f"{stats.get('failed',0)} failed")
    for v in stats.get("videos", []):
        print(f"  {Path(v['file']).name}: {v['clips']} clips")


def cmd_assets_clips(args):
    """搜索镜头级素材"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.clip_analyzer import search_clips
    results = search_clips(
        query=args.query, top_k=args.top_k, domain=args.domain,
        prefer_tags=args.prefer_tags, exclude_tags=args.exclude_tags,
    )
    if not results:
        print(f"(no clip results for query='{args.query}')")
        return
    print(f"Clip search: '{args.query}' → {len(results)} results\n")
    print(f"{'rank':<5} {'clip_id':<25} {'time':<14} {'score':<8} {'tags'}")
    print("-" * 90)
    for i, r in enumerate(results, 1):
        time_str = f"{r['start_time']:.1f}s-{r['end_time']:.1f}s"
        tags_str = ", ".join(r.get("visual_tags", [])[:5])
        print(f"{i:<5} {r['clip_id']:<25} {time_str:<14} {r['score']:<8.4f} {tags_str}")


def cmd_assets_clips_debug(args):
    """检索诊断"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.clip_analyzer import debug_search_clips
    diag = debug_search_clips(query=args.query, top_k=args.top_k, domain=args.domain)
    print(f"\nClips Debug: '{args.query}'")
    print(f"  Total clips in index: {diag['total_clips_in_index']}")
    print(f"  Results returned: {diag['results_returned']}")
    print(f"\n{'rank':<5} {'clip_id':<25} {'parent':<25} {'time':<14} {'score':<8} {'tags'}")
    print("-" * 110)
    for i, c in enumerate(diag.get("candidates", []), 1):
        time_str = f"{c['start']:.1f}s-{c['end']:.1f}s"
        tags_str = ", ".join(c.get("visual_tags", [])[:5])
        print(f"{i:<5} {c['clip_id']:<25} {c['parent_video']:<25} {time_str:<14} {c['final_score']:<8.4f} {tags_str}")


def cmd_assets_ingest(args):
    """自动识别分类入库 — probe → CLIP classify → quality → route"""
    from src.utils.logger import setup_logging; setup_logging()
    from src.assets.ingest import ingest_directory, print_ingest_report

    from_dir = getattr(args, 'from_dir', 'assets/inbox') or 'assets/inbox'
    dry_run = getattr(args, 'dry_run', True)
    mode = getattr(args, 'mode', 'copy') or 'copy'
    target_lib = getattr(args, 'target_library', 'auto') or 'auto'
    min_score = getattr(args, 'min_score', 0.25) or 0.25
    strict_q = not getattr(args, 'no_strict_quality', False)
    write_rpt = not getattr(args, 'no_report', False)

    report = ingest_directory(
        from_dir=from_dir, dry_run=dry_run, mode=mode,
        target_library=target_lib, min_score=min_score,
        strict_quality=strict_q, write_report=write_rpt,
    )
    print_ingest_report(report)

    if dry_run:
        print("\n[Dry-run complete] Use --apply to execute.")
    else:
        print(f"\n[Ingest complete] {report['stats']['production']} production, "
              f"{report['stats']['rejected']} rejected, "
              f"{report['stats']['needs_review']} needs_review")


def cmd_reference_add(args):
    """添加参考视频到 reference library"""
    from pathlib import Path
    import shutil
    vp = Path(args.video)
    if not vp.exists():
        print(f"[ERROR] Video not found: {vp}"); return
    dest_dir = Path(f"assets/reference/{args.platform}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / vp.name
    shutil.copy2(str(vp), str(dest))
    print(f"[OK] Reference added: {dest}")
    print(f"  Platform: {args.platform}")
    print(f"  Purpose:  {args.purpose}")
    print(f"  [INFO] Reference videos are for analysis only, not for production editing.")


def cmd_pipeline_make(args):
    """一键式创作管线 — rewrite → inspect → lint → edit → probe"""
    import subprocess as sp
    mode = getattr(args, 'mode', 'raw_mix') or 'raw_mix'
    report = getattr(args, 'report', '') or ''
    output_name = getattr(args, 'output_name', 'demo') or 'demo'
    preset = PRODUCTION_MODES.get(mode, {})
    label = preset.get("label", mode)
    print(f"=== Pipeline: {label} ===")

    if not report:
        test_report = Path("outputs/reports/test_video_report.json")
        real_report = Path("outputs/reports/real_test_report.json")
        report = str(real_report) if real_report.exists() else str(test_report) if test_report.exists() else ""
    if not report or not Path(report).exists():
        print("[ERROR] No report found. Please run analyze first.")
        return

    rw_mode = preset.get("rewrite_mode", "rule")
    domain = preset.get("asset_domain", "")
    domain_arg = f" --asset-domain {domain}" if domain else ""
    nick = preset.get("nick", "短剧解说" if "短剧" in mode else "科技数码")
    pref_tag = preset.get("prefer_tag", "")
    excl_tag = preset.get("exclude_tag", "")
    hard_sub = preset.get("hard_subtitle_policy", "keep")
    pref_arg = f' --prefer-tag "{pref_tag}"' if pref_tag else ""
    excl_arg = f' --exclude-tag "{excl_tag}"' if excl_tag else ""
    hs_arg = f" --hard-subtitle-policy {hard_sub}" if hard_sub else ""

    print(f"\n[1/5] Rewrite (mode={rw_mode}, nick={nick})...")
    cmd = f'python run.py rewrite -a "{report}" -o {output_name} --nick "{nick}" --rewrite-mode {rw_mode}{domain_arg}{pref_arg}{excl_arg}{hs_arg}'
    ret = sp.run(cmd, shell=True, cwd=PROJECT_ROOT)
    if ret.returncode != 0:
        print(f"[ERROR] Rewrite failed (exit={ret.returncode})")
        sys.exit(ret.returncode or 1)

    sb_path = f"outputs/storyboards/{output_name}.json"
    print(f"\n[2/5] Storyboard inspect...")
    sp.run(f'python run.py storyboard inspect -s {sb_path}', shell=True, cwd=PROJECT_ROOT)

    print(f"\n[3/5] Storyboard lint...")
    sp.run(f'python run.py storyboard lint -s {sb_path}', shell=True, cwd=PROJECT_ROOT)

    ap = preset.get("audio_policy", "mute_assets")
    bv = preset.get("bgm_volume", 0.0)
    sm = preset.get("subtitle_mode", "generated")
    spol = preset.get("subtitle_policy", "auto")
    strict_q = preset.get("strict_asset_quality", False)
    strict_arg = " --strict-asset-quality" if strict_q else ""
    qp = getattr(args, 'quality_profile', 'quick_preview') or 'quick_preview'
    allow_ph = getattr(args, 'allow_placeholders', False)
    ph_arg = " --allow-placeholders" if allow_ph else ""
    print(f"\n[4/5] Edit (quality={qp}, audio={ap}, bgm_vol={bv}, sub={sm}/{spol}, strict={strict_q})...")
    cmd = (f'python run.py edit -s {sb_path} -o outputs/videos'
           f' --use-assets{domain_arg} --audio-policy {ap} --bgm-volume {bv}'
           f' --subtitle-mode {sm} --subtitle-policy {spol}{strict_arg}'
           f' --quality-profile {qp}{ph_arg}')
    ret = sp.run(cmd, shell=True, cwd=PROJECT_ROOT)
    if ret.returncode != 0:
        print(f"[ERROR] Edit failed (exit={ret.returncode})")
        sys.exit(ret.returncode or 1)

    vp = f"outputs/videos/{output_name}_{qp}.mp4"
    print(f"\n[5/5] Video probe...")
    sp.run(f'python run.py video probe -i {vp}', shell=True, cwd=PROJECT_ROOT)

    print(f"\n=== Pipeline complete: {label} ===")
    print(f"  Storyboard: {sb_path}")
    print(f"  Video:      {vp}")


def cmd_web(args):
    """启动 Web UI"""
    import subprocess
    subprocess.run([
        sys.executable, "-m", "streamlit", "run",
        str(PROJECT_ROOT / "src" / "ui" / "app.py"),
        "--server.port", str(args.port),
    ])


def cmd_health(args):
    """系统健康检查 — 验证运行环境是否就绪"""
    print("=" * 55)
    print("  Video AI Workbench — Health Check")
    print("=" * 55)

    checks_ok = 0
    checks_warn = 0

    # 1. Python version
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    print(f"  Python version        : {py_ver}")
    checks_ok += 1

    # 2. Project root
    print(f"  PROJECT_ROOT          : {PROJECT_ROOT}")
    print(f"  CWD                   : {Path.cwd()}")
    checks_ok += 1

    # 3. config.yaml
    config_yaml = PROJECT_ROOT / "config.yaml"
    exists_cfg = config_yaml.exists()
    print(f"  config.yaml           : {'FOUND' if exists_cfg else 'MISSING'}")
    if exists_cfg:
        checks_ok += 1
    else:
        checks_warn += 1

    # 4. Database
    try:
        from src.config import get_config
        cfg = get_config()
        db_path = cfg.paths.db_path
        db_exists = Path(db_path).exists()
        print(f"  Database              : {db_path} ({'EXISTS' if db_exists else 'NOT FOUND'})")
        checks_ok += 1
    except Exception as e:
        print(f"  Database              : ERROR - {e}")
        checks_warn += 1
        cfg = None

    # 5. FFmpeg
    ffmpeg_path = os.environ.get("IMAGEIO_FFMPEG_EXE", "")
    if not ffmpeg_path and cfg:
        ffmpeg_path = cfg.ffmpeg.get("executable", "")
    ffmpeg_ok = bool(ffmpeg_path and Path(ffmpeg_path).exists())
    print(f"  FFmpeg                : {ffmpeg_path} ({'OK' if ffmpeg_ok else 'MISSING'})")
    if ffmpeg_ok:
        checks_ok += 1
    else:
        checks_warn += 1

    # 6. Cache directories
    for var, label in [
        ("PIP_CACHE_DIR", "PIP_CACHE_DIR"),
        ("TORCH_HOME", "TORCH_HOME"),
        ("HF_HOME", "HF_HOME"),
        ("WHISPER_CACHE_DIR", "WHISPER_CACHE_DIR"),
    ]:
        val = os.environ.get(var, "")
        exists_dir = bool(val and Path(val).exists())
        print(f"  {label:24s}: {val or '(not set)'} {'[OK]' if exists_dir else '[MISSING]' if val else ''}")
        checks_ok += 1

    # 7. TEMP
    for var in ["TEMP", "TMP"]:
        val = os.environ.get(var, "")
        print(f"  {var:24s}: {val or '(not set)'}")
    checks_ok += 1

    # 8. API Keys (yes/no only)
    for var in ["DEEPSEEK_API_KEY", "OPENAI_API_KEY"]:
        val = os.environ.get(var, "")
        print(f"  {var:24s}: {'SET' if val else 'NOT SET'}")
    checks_ok += 1

    # 9. Test video
    test_video = PROJECT_ROOT / "outputs" / "test_video.mp4"
    tv_ok = test_video.exists()
    print(f"  outputs/test_video.mp4: {'FOUND' if tv_ok else 'MISSING (needed for analyze)'}")
    if tv_ok:
        checks_ok += 1
    else:
        checks_warn += 1

    # 10. Asset library
    try:
        from src.db import get_session
        from src.models import Asset
        s = get_session()
        asset_count = s.query(Asset).count()
        s.close()
        print(f"  Asset library         : {asset_count} items")
    except Exception as e:
        print(f"  Asset library         : ERROR - {e}")
    checks_ok += 1

    # 11. LLM backend
    llm_mock = False
    try:
        from src.rewriter.llm_client import (
            get_llm_client, FallbackLLMClient, MockOnlyClient,
            DeepSeekClient, OpenAIClient, OllamaClient,
        )
        llm = get_llm_client()
        # detect mock: check if all real backends are absent
        if isinstance(llm, FallbackLLMClient):
            real_clients = [c for c in llm.clients if not isinstance(c, MockOnlyClient)]
            if real_clients:
                # show specific backend names
                names = []
                for c in real_clients:
                    if isinstance(c, DeepSeekClient):
                        names.append("DeepSeek API")
                    elif isinstance(c, OpenAIClient):
                        names.append("OpenAI API")
                    elif isinstance(c, OllamaClient):
                        names.append(f"Ollama ({c.model})")
                    else:
                        names.append(type(c).__name__)
                print(f"  LLM backend           : {', '.join(names)}")
            else:
                print(f"  LLM backend           : MOCK (no API keys or local models)")
                llm_mock = True
                checks_warn += 1
        else:
            print(f"  LLM backend           : {type(llm).__name__}")
    except Exception as e:
        print(f"  LLM backend           : ERROR - {e}")
        checks_warn += 1

    # Summary
    print("-" * 55)
    if checks_warn == 0:
        print("  [OK] Environment is ready.")
    elif checks_warn == 1 and llm_mock:
        print("  [WARN] Environment is usable, but LLM is mock mode.")
    else:
        print(f"  [WARN] {checks_warn} issue(s) found. See above for details.")
    print("=" * 55)


# ═══════════════════════════════════════════════════════════════
# Phase 2.4.0: Blueprint commands
# ═══════════════════════════════════════════════════════════════

def cmd_blueprint_extract(args):
    """从 analysis report 提取参考蓝图"""
    from src.blueprint.extractor import extract_blueprint

    bp = extract_blueprint(args.report)
    bp.save_json(args.output)
    print(f"[OK] Blueprint extracted: {args.output}")
    print(f"  ID:       {bp.blueprint_id}")
    print(f"  Beats:    {len(bp.story_beats)}")
    print(f"  Slots:    {len(bp.timeline_slots)}")
    print(f"  Warnings: {len(bp.extraction_warnings)}")
    for w in bp.extraction_warnings:
        print(f"    - {w}")


def cmd_blueprint_validate(args):
    """验证蓝图 JSON"""
    from src.blueprint.validator import validate_blueprint_file

    passed, errors = validate_blueprint_file(args.input)
    if passed:
        print("Blueprint validation: PASS")
    else:
        print("Blueprint validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_inspect(args):
    """查看蓝图概要"""
    import json

    p = Path(args.input)
    if not p.exists():
        print(f"[ERROR] Blueprint not found: {p}")
        sys.exit(1)
    data = json.loads(p.read_text(encoding="utf-8"))

    bp_id = data.get("blueprint_id", "?")
    source = data.get("source", {})
    gs = data.get("global_structure", {})
    beats = data.get("story_beats", [])
    slots = data.get("timeline_slots", [])
    warnings = data.get("extraction_warnings", [])
    audio = data.get("audio_blueprint", {})
    sub = data.get("subtitle_blueprint", {})
    quality = data.get("quality", {})

    # Count known vs unknown fields
    total_fields = 0
    known_fields = 0

    def _count(obj, prefix=""):
        nonlocal total_fields, known_fields
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("source_evidence", "extraction_warnings"):
                    continue
                total_fields += 1
                if v is not None and v != "" and v != "unknown" and v != []:
                    known_fields += 1
                if isinstance(v, (dict, list)):
                    _count(v, f"{prefix}{k}.")
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    _count(item, prefix)

    _count(data)
    known_ratio = known_fields / max(total_fields, 1)

    # Slot durations
    slot_durs = [s.get("duration_sec", 0) for s in slots if isinstance(s.get("duration_sec"), (int, float))]
    avg_slot = sum(slot_durs) / max(len(slot_durs), 1)

    print(f"Blueprint ID:       {bp_id}")
    print(f"Source duration:    {source.get('duration_sec', '?')}s")
    print(f"Domain:             {gs.get('content_domain', '?')}")
    print(f"Hook type:          {gs.get('hook_type', '?')}")
    print(f"Story beat count:   {len(beats)}")
    print(f"Timeline slot count:{len(slots)}")
    print(f"Average slot dur:   {avg_slot:.2f}s")
    print(f"Known/unknown:      {known_fields}/{total_fields} ({known_ratio:.0%})")
    print(f"Warnings:           {len(warnings)}")
    for w in warnings[:10]:
        print(f"  - {w}")
    if len(warnings) > 10:
        print(f"  ... and {len(warnings) - 10} more")

    # Validation
    from src.blueprint.validator import validate_blueprint
    passed, errors = validate_blueprint(data)
    print(f"Validation result:  {'PASS' if passed else 'FAIL'}")
    if errors:
        for e in errors[:5]:
            print(f"  - {e}")


def cmd_blueprint_map_script(args):
    """将脚本映射到蓝图时间轴"""
    from src.blueprint.mapper import map_script_to_blueprint

    mbp = map_script_to_blueprint(
        blueprint_path=args.blueprint,
        script_path=args.script,
        chars_per_second=args.chars_per_second,
    )
    mbp.save_json(args.output)
    print(f"[OK] Mapped blueprint saved: {args.output}")
    print(f"  Mapping ID:       {mbp.mapping_id}")
    print(f"  Script units:     {len(mbp.script_units)}")
    print(f"  Mapped slots:     {len(mbp.mapped_slots)}")
    print(f"  Unmapped units:   {len(mbp.unmapped_units)}")
    print(f"  Empty narration:  {mbp.quality.empty_narration_slots}")
    print(f"  Avg cap ratio:    {mbp.quality.avg_capacity_ratio:.3f}")
    print(f"  Max cap ratio:    {mbp.quality.max_capacity_ratio:.3f}")
    for w in mbp.mapping_warnings:
        print(f"  [WARN] {w}")


def cmd_blueprint_validate_mapping(args):
    """验证映射蓝图"""
    from src.blueprint.mapping_validator import validate_mapping_file

    passed, errors = validate_mapping_file(args.input, args.blueprint)
    if passed:
        print("Mapping validation: PASS")
    else:
        print("Mapping validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_inspect_mapping(args):
    """查看映射蓝图概要"""
    import json

    p = Path(args.input)
    if not p.exists():
        print(f"[ERROR] Mapped blueprint not found: {p}")
        sys.exit(1)
    data = json.loads(p.read_text(encoding="utf-8"))

    q = data.get("quality", {})
    policy = data.get("mapping_policy", {})

    print(f"Mapping ID:           {data.get('mapping_id', '?')}")
    print(f"Source Blueprint ID:  {data.get('source_blueprint_id', '?')}")
    print(f"Script unit count:    {len(data.get('script_units', []))}")
    print(f"Mapped slot count:    {len(data.get('mapped_slots', []))}")
    print(f"Slots with narration: {q.get('slots_with_narration', '?')}")
    print(f"Empty narration slots:{q.get('empty_narration_slots', '?')}")
    print(f"Average capacity ratio:{q.get('avg_capacity_ratio', 0):.3f}")
    print(f"Maximum capacity ratio:{q.get('max_capacity_ratio', 0):.3f}")
    print(f"Unmapped unit count:  {len(data.get('unmapped_units', []))}")
    print(f"Warnings:             {len(data.get('mapping_warnings', []))}")
    for w in data.get("mapping_warnings", [])[:10]:
        print(f"  - {w}")

    # Validation
    from src.blueprint.mapping_validator import validate_mapping
    passed, errors = validate_mapping(data)
    print(f"Validation result:    {'PASS' if passed else 'FAIL'}")
    if errors:
        for e in errors[:5]:
            print(f"  - {e}")


def cmd_blueprint_to_storyboard(args):
    """映射蓝图 → 分镜表"""
    from src.blueprint.storyboard_adapter import adapt_to_storyboard, save_storyboard

    try:
        sb = adapt_to_storyboard(args.mapping, args.blueprint)
    except RuntimeError as e:
        print(f"[BLOCKED] {e}")
        sys.exit(1)

    path = save_storyboard(sb, args.output)
    silence = sum(1 for s in sb["storyboard"] if s.get("is_silent_slot"))
    print(f"[OK] Storyboard saved: {path}")
    print(f"  Adapter ID:  {sb['adapter_id']}")
    print(f"  Shots:       {sb['shot_count']}")
    print(f"  Silent slots:{silence}")
    print(f"  Domain:      {sb['asset_domain'] or '(generic)'}")
    print(f"  Duration:    {sb['duration_total_sec']:.1f}s")
    for w in sb.get("generation_warnings", []):
        print(f"  [WARN] {w}")


def cmd_blueprint_validate_storyboard(args):
    """验证适配器生成的分镜表"""
    from src.blueprint.storyboard_adapter_validator import validate_adapter_file

    passed, errors = validate_adapter_file(args.input, args.mapping, args.blueprint)
    if passed:
        print("Storyboard adapter validation: PASS")
    else:
        print("Storyboard adapter validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_retrieval_dry_run(args):
    """检索预演 — 不写回素材路径"""
    from src.blueprint.retrieval_planner import plan_retrieval, AssetSearchContext
    from src.blueprint.retrieval_plan_validator import validate_retrieval_plan
    from pathlib import Path

    search_context = None

    # ── --asset-db is reserved and unsupported ──
    if getattr(args, "asset_db", None):
        print(
            "[FATAL] --asset-db is reserved for a future database retrieval backend "
            "and is not supported by the current metadata/CLIP retrieval backend.",
            file=sys.stderr,
        )
        sys.exit(2)

    has_context = (getattr(args, "asset_root", None) or getattr(args, "asset_metadata_root", None)
                   or getattr(args, "no_production_fallback", False))
    if has_context:
        search_context = AssetSearchContext(
            asset_root=Path(args.asset_root) if getattr(args, "asset_root", None) else None,
            metadata_root=Path(args.asset_metadata_root) if getattr(args, "asset_metadata_root", None) else None,
            database_path=Path(args.asset_db) if getattr(args, "asset_db", None) else None,
            allow_production_fallback=not getattr(args, "no_production_fallback", False),
        )

    plan = plan_retrieval(
        storyboard_path=args.storyboard,
        top_k=args.top_k,
        output_path=args.output,
        search_context=search_context,
    )
    q = plan["quality"]
    print(f"[OK] Retrieval plan saved: {args.output}")
    print(f"  Plan ID:      {plan['plan_id']}")
    print(f"  Backend:      {plan['retrieval_backend']}")
    print(f"  Model loads:  {plan['model_loads']}")
    print(f"  Total shots:  {q['total_shots']}")
    print(f"  With candidates: {q['shots_with_candidates']}")
    print(f"  Empty shots:  {q['empty_shots']}")
    print(f"  Total candidates: {q['total_candidates']}")
    print(f"  Avg/shot:     {q['avg_candidates_per_shot']}")
    for w in plan.get("warnings", []):
        print(f"  [WARN] {w}")

    # Validate (use same metadata_root + fallback policy as retrieval)
    metadata_root = getattr(args, "asset_metadata_root", None)
    allow_fb = not getattr(args, "no_production_fallback", False)
    passed, errors = validate_retrieval_plan(plan, metadata_root=metadata_root,
                                              allow_production_fallback=allow_fb)
    if passed:
        print(f"  Plan validation: PASS")
    else:
        print(f"  Plan validation: FAIL")
        for e in errors[:5]:
            print(f"    - {e}")


def cmd_blueprint_validate_retrieval_plan(args):
    """验证检索计划"""
    from src.blueprint.retrieval_plan_validator import validate_plan_file
    metadata_root = getattr(args, "asset_metadata_root", None)
    allow_fb = not getattr(args, "no_production_fallback", False)
    passed, errors = validate_plan_file(args.input, metadata_root=metadata_root,
                                         allow_production_fallback=allow_fb)
    if passed:
        print("Retrieval plan validation: PASS")
    else:
        print("Retrieval plan validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_bind_assets(args):
    """绑定候选素材到分镜表"""
    from src.blueprint.candidate_selector import bind_assets
    try:
        result = bind_assets(
            storyboard_path=args.storyboard,
            retrieval_plan_path=args.retrieval_plan,
            strict=args.strict,
            output_path=args.output,
        )
    except RuntimeError as e:
        print(f"[BLOCKED] {e}")
        sys.exit(1)
    s = result["binding_summary"]
    print(f"[OK] Bound storyboard saved: {args.output}")
    print(f"  Binding ID:    {result['binding_id']}")
    print(f"  Bound shots:   {s['bound_shots']}/{s['total_shots']}")
    print(f"  Unique parents:{s['unique_parents']}")
    print(f"  Unique segments:{s['unique_segments']}")
    for w in result.get("binding_warnings", []):
        print(f"  [WARN] {w}")


def cmd_blueprint_validate_bound_storyboard(args):
    """验证绑定分镜表"""
    from src.blueprint.bound_storyboard_validator import validate_bound_file
    passed, errors = validate_bound_file(args.input, args.storyboard, args.retrieval_plan)
    if passed:
        print("Bound storyboard validation: PASS")
    else:
        print("Bound storyboard validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_render_bound(args):
    """渲染绑定分镜表"""
    from src.blueprint.render_bridge import render_bound_storyboard

    try:
        manifest = render_bound_storyboard(
            bound_path=args.bound_storyboard,
            output_video=args.output,
            quality_profile=args.quality,
            manifest_path=args.manifest,
            source_storyboard_path=args.source_storyboard,
            retrieval_plan_path=args.retrieval_plan,
        )
    except RuntimeError as e:
        print(f"[BLOCKED] {e}")
        sys.exit(1)

    print(f"[OK] Preview rendered: {manifest['output_video']}")
    print(f"  Render ID:     {manifest['render_id']}")
    print(f"  Fingerprint:   {manifest.get('render_fingerprint', 'N/A')}")
    print(f"  Resolution:    {manifest['output_width']}x{manifest['output_height']}")
    print(f"  Duration:      {manifest['output_duration_sec']:.1f}s")
    print(f"  FPS:           {manifest['output_fps']}")
    print(f"  Audio:         {manifest['output_has_audio']}")
    print(f"  Size:          {manifest['output_size_bytes'] / 1024:.0f} KB")
    print(f"  Shots:         {manifest['shot_count']}")
    print(f"  Placeholders:  {manifest['placeholder_count']}")
    print(f"  Fallbacks:     {manifest['fallback_count']}")
    print(f"  Render time:   {manifest['render_time_sec']:.0f}s")
    if args.manifest:
        print(f"  Manifest:      {args.manifest}")


def cmd_blueprint_validate_render_manifest(args):
    """验证渲染清单"""
    from src.blueprint.render_manifest_validator import validate_manifest_file

    passed, errors = validate_manifest_file(args.input)
    if passed:
        print("Manifest validation: PASS")
    else:
        print("Manifest validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_plan_job(args):
    """生成生产作业计划（仅干运行，不执行任何阶段）"""
    from src.blueprint.job_planner import plan_job, save_job_plan

    try:
        job_plan = plan_job(
            analysis_report=args.report,
            script_input=args.script,
            content_domain=args.content_domain,
            output_root=args.output_root,
            quality_profile=args.quality,
            strict=args.strict,
            source_video=args.source_video or "",
        )
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(2)

    plan_path = save_job_plan(job_plan)
    ss = job_plan["stage_summary"]

    print(f"[OK] Job plan saved: {plan_path}")
    print(f"  Job ID:        {job_plan['job_id']}")
    print(f"  Fingerprint:   {job_plan['job_fingerprint']}")
    print(f"  Domain:        {job_plan['content_domain']} → {job_plan['asset_domain']}")
    print(f"  Quality:       {job_plan['quality_profile']}")
    print(f"  Strict:        {job_plan['strict_binding']}")
    print(f"  Executable:    {job_plan['executable']}")
    print(f"  Stages:        total={ss['total']} ready={ss['ready']} blocked={ss['blocked']}")
    if not job_plan["executable"]:
        print(f"  Blocking errors:")
        for e in job_plan["blocking_errors"]:
            print(f"    - {e}")
    if args.plan_output:
        import shutil
        from pathlib import Path as _P
        dest = _P(args.plan_output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(plan_path), str(dest))
        print(f"  Plan copy:     {dest}")


def cmd_blueprint_validate_job_plan(args):
    """验证生产作业计划"""
    from src.blueprint.job_plan_validator import validate_job_plan_file

    passed, errors = validate_job_plan_file(args.input)
    if passed:
        print("Job plan validation: PASS")
    else:
        print("Job plan validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def cmd_blueprint_inspect_job_plan(args):
    """查看生产作业计划概要"""
    import json
    p = Path(args.input)
    if not p.exists():
        print(f"[ERROR] Job plan not found: {p}")
        sys.exit(1)
    plan = json.loads(p.read_text(encoding="utf-8"))
    ss = plan.get("stage_summary", {})

    print(f"Job ID:        {plan.get('job_id', '?')}")
    print(f"Fingerprint:   {plan.get('job_fingerprint', '?')}")
    print(f"Mode:          {plan.get('mode', '?')}")
    print(f"Domain:        {plan.get('content_domain', '?')} → {plan.get('asset_domain', '?')}")
    print(f"Quality:       {plan.get('quality_profile', '?')}")
    print(f"Executable:    {plan.get('executable', '?')}")
    print(f"Stages:        total={ss.get('total', '?')} ready={ss.get('ready', '?')} blocked={ss.get('blocked', '?')}")
    print()
    for s in plan.get("stages", []):
        status_icon = {"ready": "✓", "blocked": "✗", "skipped": "→"}.get(s["status"], "?")
        print(f"  [{status_icon}] {s['stage_type']:25s} status={s['status']:8s}")
        if s.get("blocking_reason"):
            print(f"       blocked: {s['blocking_reason']}")
        if s.get("expected_output_id") == "pending":
            out_files = [str(v) for v in s.get("outputs", {}).values()]
            for of in out_files:
                print(f"       → {of}")


def cmd_blueprint_run_job(args):
    """执行Job Plan（逐阶段运行）"""
    from src.blueprint.job_executor import run_job

    try:
        state = run_job(
            plan_path=args.plan,
            stop_after=args.stop_after,
            state_path_override=args.state_output,
            force_new_runtime=args.force_new_runtime,
        )
    except RuntimeError as e:
        print(f"[BLOCKED] {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(2)

    if state["status"] in ("failed", "blocked"):
        print(f"[{state['status'].upper()}] Job execution {state['status']}")
    else:
        print(f"[OK] Job execution finished")
    print(f"  Runtime ID:   {state['runtime_id']}")
    print(f"  Status:        {state['status']}")
    print(f"  Current stage: {state.get('current_stage', 'N/A')}")
    for s in state["stages"]:
        icon = {"succeeded": "+", "failed": "X", "pending": ".", "running": ">",
                "blocked": "B", "skipped": "-"}.get(s["status"], "?")
        print(f"  [{icon}] {s['stage_type']:25s} {s['status']:10s} attempt={s['attempt']}")
        if s.get("error"):
            print(f"       error: {s['error'][:100]}")
    if state["status"] in ("failed", "blocked"):
        sys.exit(1)


def cmd_blueprint_resume_job(args):
    """断点续跑Job"""
    from src.blueprint.job_executor import resume_job

    try:
        state = resume_job(
            state_path=args.state,
            stop_after=args.stop_after,
        )
    except RuntimeError as e:
        print(f"[BLOCKED] {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(2)

    if state["status"] in ("failed", "blocked"):
        print(f"[{state['status'].upper()}] Job resumed with status {state['status']}")
    else:
        print(f"[OK] Job resumed")
    print(f"  Runtime ID:   {state['runtime_id']}")
    print(f"  Status:        {state['status']}")
    for s in state["stages"]:
        icon = {"succeeded": "+", "failed": "X", "pending": ".", "running": ">",
                "blocked": "B", "skipped": "-"}.get(s["status"], "?")
        print(f"  [{icon}] {s['stage_type']:25s} {s['status']:10s} attempt={s['attempt']}")
        if s.get("error"):
            print(f"       error: {s['error'][:100]}")
    if state["status"] in ("failed", "blocked"):
        sys.exit(1)


def cmd_blueprint_job_status(args):
    """查看Job运行状态"""
    from src.blueprint.job_state import read_state

    state = read_state(Path(args.state))
    if state is None:
        print(f"[ERROR] State file not found or corrupt: {args.state}")
        sys.exit(1)

    if args.json:
        import json as _json
        print(_json.dumps(state, ensure_ascii=False, indent=2))
        return

    print(f"Runtime ID:     {state['runtime_id']}")
    print(f"Job ID:         {state['job_id']}")
    print(f"Status:         {state['status']}")
    print(f"Current stage:  {state.get('current_stage', 'N/A')}")
    print(f"Attempt count:  {state.get('attempt_count', 1)}")
    print(f"Last error:     {state.get('last_error') or '(none)'}")
    print()
    for s in state["stages"]:
        icon = {"succeeded": "+", "failed": "X", "pending": ".", "running": ">",
                "blocked": "B", "skipped": "-"}.get(s["status"], "?")
        print(f"  [{icon}] {s['stage_type']:25s} {s['status']:10s} "
              f"attempt={s['attempt']} exit={s.get('exit_code', '?')} "
              f"dur={s.get('duration_sec', '?')}s")
        if s.get("error"):
            print(f"       error: {s['error'][:120]}")


# Phase 2.5.1 Trend CLI imports (lightweight, no heavy deps)
def _cmd_trend_collect(args):
    from src.agents.trend.cli import cmd_trend_collect
    cmd_trend_collect(args)


def _cmd_trend_list(args):
    from src.agents.trend.cli import cmd_trend_list
    cmd_trend_list(args)


# Phase 2.5.2 - 2.6 CLI imports — real implementations below at lines 2264+
# Phase 2.6 Script CLI imports
def _cmd_script_generate(args):
    from src.agents.intelligence.insight import load_viral_data, load_deconstruction_data, extract_insights
    from src.agents.intelligence.strategy import synthesize_strategy
    from src.agents.memory.retriever import search_memories
    from src.agents.script.generator import generate_script
    from src.agents.script.report import save_script, print_script

    viral = load_viral_data()
    decon = load_deconstruction_data()
    insights = extract_insights(viral, decon)
    strategy = synthesize_strategy(insights, viral, decon).to_dict()

    # Determine category from strategy
    topics = strategy.get("topic_direction", ["科技"])
    keyword = args.keyword or (topics[0] if topics else "科技")
    mem_results = search_memories(keyword, limit=args.memory_limit or 5)
    memories = mem_results.get("results", [])

    category = args.category or (topics[0] if topics else "科技")
    hook = args.hook or (
        strategy.get("recommended_hooks", ["悬念型"])[0] if strategy.get("recommended_hooks") else "悬念型"
    )

    script = generate_script(strategy, memories, category=category, hook_type=hook)
    if script is None:
        print("[ERROR] Failed to generate script — insufficient data")
        return

    print_script(script)
    path = save_script(script, args.output or "outputs/script_reports")
    print(f"Script saved: {path}")


def _cmd_video_analyze(args):
    from src.agents.video_understanding.analyzer import analyze_video
    from src.agents.video_understanding.report import save_video_analysis, print_analysis

    bp = analyze_video(args.input)
    print_analysis(bp)
    path = save_video_analysis(bp, args.output or None)
    print(f"Analysis saved: {path}")


def _cmd_script_optimize(args):
    from src.agents.intelligence.insight import load_viral_data, load_deconstruction_data, extract_insights
    from src.agents.intelligence.strategy import synthesize_strategy
    from src.agents.memory.retriever import search_memories
    from src.agents.script.generator import generate_script
    from src.agents.script.optimizer import optimize_script
    from src.agents.script.report import save_script, print_script

    viral = load_viral_data()
    decon = load_deconstruction_data()
    insights = extract_insights(viral, decon)
    strategy = synthesize_strategy(insights, viral, decon).to_dict()

    topics = strategy.get("topic_direction", ["科技"])
    keyword = args.keyword or (topics[0] if topics else "科技")
    mem_results = search_memories(keyword, limit=args.memory_limit or 5)
    memories = mem_results.get("results", [])
    category = args.category or (topics[0] if topics else "科技")
    hook = args.hook or (
        strategy.get("recommended_hooks", ["悬念型"])[0] if strategy.get("recommended_hooks") else "悬念型")

    script = generate_script(strategy, memories, category=category, hook_type=hook)
    if script is None:
        print("[ERROR] Failed to generate script")
        return

    optimized, evaluation = optimize_script(script, max_rounds=args.rounds or 3)

    print(f"Optimization complete: score {evaluation.overall_score:.0f}/100")
    print(f"  Hook: {evaluation.hook_score:.0f}  Structure: {evaluation.structure_score:.0f}  Emotion: {evaluation.emotion_score:.0f}")
    print(f"  Retention risk: {evaluation.retention_risk}")
    print(f"  Improvements applied: {len(optimized.optimization_history)} rounds")

    print_script(optimized)
    path = save_script(optimized, args.output or "outputs/script_reports/optimized")
    print(f"Optimized script saved: {path}")


def _cmd_memory_build(args):
    from src.agents.memory.index import build_index
    from src.agents.memory.report import export_memories, print_memory_stats

    imported = build_index(force=args.force)
    print(f"Index built: {imported} items")
    print_memory_stats()
    if args.output:
        path = export_memories(args.output)
        print(f"Exported: {path}")


def _cmd_memory_search(args):
    from src.agents.memory.retriever import search_memories
    from src.agents.memory.report import print_search_results

    results = search_memories(args.keyword, limit=args.limit or 20)
    print_search_results(results)
    if args.output:
        from pathlib import Path
        import json as _json
        p = Path(args.output)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Exported: {p}")


def _cmd_intelligence_analyze(args):
    from src.agents.intelligence.insight import load_viral_data, load_deconstruction_data, extract_insights
    from src.agents.intelligence.strategy import synthesize_strategy
    from src.agents.intelligence.report import save_intelligence_report, print_strategy

    viral = load_viral_data()
    decon = load_deconstruction_data()

    if viral.get("total_analyzed", 0) == 0 and decon.get("total_deconstructed", 0) == 0:
        print("[WARN] No reports found. Run 'viral analyze' and 'deconstruct analyze' first.")
        return

    insights = extract_insights(viral, decon)
    strategy = synthesize_strategy(insights, viral, decon)
    print_strategy(strategy)
    path = save_intelligence_report(strategy, args.output or "outputs/intelligence_reports")
    print(f"Report saved: {path}")


def _cmd_deconstruct_analyze(args):
    from src.agents.deconstruction.extractor import MockExtractor
    from src.agents.deconstruction.report import save_deconstruction_report, print_deconstruction_summary

    extractor = MockExtractor()
    report = extractor.deconstruct_all()

    if report.total_deconstructed == 0:
        print("[WARN] No hot content data found. Run 'python run.py trend collect' first.")
        return

    print_deconstruction_summary(report)
    path = save_deconstruction_report(report, args.output or "outputs/deconstruction_reports")
    print(f"Report saved: {path}")


def _cmd_viral_analyze(args):
    from src.agents.viral.analyzer import MockAnalyzer
    from src.agents.viral.report import save_viral_report, print_report_summary

    analyzer = MockAnalyzer()
    report = analyzer.analyze_all()

    if report.total_analyzed == 0:
        print("[WARN] No hot content data found. Run 'python run.py trend collect' first.")
        return

    print_report_summary(report)
    path = save_viral_report(report, args.output or "outputs/viral_reports")
    print(f"Report saved: {path}")


def cmd_blueprint_validate_job_state(args):
    """验证Job运行时状态"""
    from src.blueprint.job_runtime_validator import validate_job_state_file

    passed, errors = validate_job_state_file(args.input)
    if passed:
        print("Job state validation: PASS")
    else:
        print("Job state validation: FAIL")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="短视频AI运营工作台",
        prog="video-ai",
    )
    sub = parser.add_subparsers(dest="command", help="可用命令")

    p_init = sub.add_parser("init", help="初始化数据库和配置")
    p_init.set_defaults(func=cmd_init)

    p_crawl = sub.add_parser("crawl", help="运行爬虫采集")
    p_crawl.add_argument("--platform", default="xiaohongshu", choices=["xiaohongshu", "douyin"])
    p_crawl.add_argument("--keyword", default="科技数码")
    p_crawl.add_argument("--days", type=int, default=7)
    p_crawl.add_argument("--max-results", type=int, default=50)
    p_crawl.add_argument("--cookie", default="", help="Cookie字符串（从浏览器复制）")
    p_crawl.add_argument("--import-csv", default="", help="从CSV文件导入（爬虫降级方案）")
    p_crawl.set_defaults(func=cmd_crawl)

    p_assets = sub.add_parser("assets", help="素材库管理")
    p_assets_sub = p_assets.add_subparsers(dest="action")
    p_assets_scan = p_assets_sub.add_parser("scan", help="扫描本地素材目录并入库")
    p_assets_scan.add_argument("--dir", default="", help="素材目录（默认config中的配置）")
    p_assets_scan.set_defaults(func=cmd_assets_scan)
    p_assets_search = p_assets_sub.add_parser("search", help="搜索相似素材")
    p_assets_search.add_argument("query", help="搜索文本或图片路径")
    p_assets_search.add_argument("--top-k", type=int, default=10)
    p_assets_search.set_defaults(func=cmd_assets_search)
    p_assets_stats = p_assets_sub.add_parser("stats", help="查看素材库统计")
    p_assets_stats.set_defaults(func=cmd_assets_stats)
    p_assets_slice = p_assets_sub.add_parser("slice", help="视频切片+分析+索引")
    p_assets_slice.add_argument("--video", required=True, help="视频路径")
    p_assets_slice.add_argument("--clip-duration", type=float, default=5.0, help="每段时长(秒)")
    p_assets_slice.set_defaults(func=cmd_assets_slice)
    p_assets_slice_batch = p_assets_sub.add_parser("slice-batch", help="批量切片")
    p_assets_slice_batch.add_argument("--library", default="production", help="库类型")
    p_assets_slice_batch.add_argument("--domain", default="", help="素材域")
    p_assets_slice_batch.add_argument("--clip-duration", type=float, default=5.0, help="每段时长(秒)")
    p_assets_slice_batch.add_argument("--overlap", type=float, default=0.5, help="重叠(秒)")
    p_assets_slice_batch.set_defaults(func=cmd_assets_slice_batch)
    p_assets_clips = p_assets_sub.add_parser("clips", help="搜索镜头级素材")
    p_assets_clips.add_argument("--query", "-q", required=True, help="搜索关键词")
    p_assets_clips.add_argument("--top-k", "-k", type=int, default=10, help="返回结果数")
    p_assets_clips.add_argument("--domain", default="", help="素材域")
    p_assets_clips.add_argument("--prefer-tags", default="", help="优先标签")
    p_assets_clips.add_argument("--exclude-tags", default="", help="排除标签")
    p_assets_clips.set_defaults(func=cmd_assets_clips)
    p_assets_clips_debug = p_assets_sub.add_parser("clips-debug", help="检索诊断")
    p_assets_clips_debug.add_argument("--query", "-q", required=True, help="搜索关键词")
    p_assets_clips_debug.add_argument("--domain", default="", help="素材域")
    p_assets_clips_debug.add_argument("--top-k", "-k", type=int, default=30, help="返回结果数")
    p_assets_clips_debug.set_defaults(func=cmd_assets_clips_debug)

    p_assets_debug = p_assets_sub.add_parser("debug-match", help="调试素材匹配")
    p_assets_debug.add_argument("--query", "-q", required=True, help="搜索关键词")
    p_assets_debug.add_argument("--media-type", "-m", choices=["video", "image", "audio"], default=None, help="限定媒体类型")
    p_assets_debug.add_argument("--top-k", "-k", type=int, default=10, help="返回结果数")
    p_assets_debug.add_argument("--asset-domain", default="", choices=["", "short_drama", "fitness", "scenery"], help="限定素材域")
    p_assets_debug.add_argument("--prefer-tag", default="", help="优先标签（逗号分隔）")
    p_assets_debug.add_argument("--exclude-tag", default="", help="排除标签（逗号分隔）")
    p_assets_debug.add_argument("--library", default="", help="库类型过滤（production/reference/rejected）")
    p_assets_debug.add_argument("--strict-asset-quality", action="store_true", help="严格素材质量：禁用flagged素材")
    p_assets_debug.set_defaults(func=cmd_assets_debug_match)
    p_assets_prune = p_assets_sub.add_parser("prune", help="清理数据库中已不存在或排除的素材记录")
    p_assets_prune.set_defaults(func=cmd_assets_prune)
    p_assets_lint = p_assets_sub.add_parser("lint", help="检查素材库质量")
    p_assets_lint.add_argument("--asset-domain", default="", help="限定素材域")
    p_assets_lint.set_defaults(func=cmd_assets_lint)
    p_assets_classify = p_assets_sub.add_parser("classify", help="自动分类素材并给出建议")
    p_assets_classify.add_argument("--dir", default="assets/local", help="扫描目录")
    p_assets_classify.add_argument("--target", default="production", choices=["production","reference","rejected"], help="目标库类型")
    p_assets_classify.add_argument("--apply", action="store_true", help="实际移动文件")
    p_assets_classify.set_defaults(func=cmd_assets_classify)
    p_assets_index = p_assets_sub.add_parser("index", help="为素材生成CLIP嵌入")
    p_assets_index.add_argument("--library", default="production", choices=["production","reference","rejected","all"], help="库类型")
    p_assets_index.add_argument("--media-type", default="video", choices=["video","image","audio","all"], help="媒体类型")
    p_assets_index.add_argument("--limit", type=int, default=999, help="最大索引数量")
    p_assets_index.set_defaults(func=cmd_assets_index)
    p_assets_reset = p_assets_sub.add_parser("reset", help="清空素材表和索引缓存（不删文件）")
    p_assets_reset.set_defaults(func=cmd_assets_reset)
    p_assets_migrate = p_assets_sub.add_parser("migrate", help="迁移素材到 production/reference/rejected")
    p_assets_migrate.add_argument("--from", dest="from_dir", default="assets/local", help="源目录")
    p_assets_migrate.add_argument("--to-library", default="production", choices=["production","reference","rejected"], help="目标库类型")
    p_assets_migrate.add_argument("--mode", default="copy", choices=["copy","move"], help="copy=复制, move=移动")
    p_assets_migrate.add_argument("--apply", action="store_true", help="实际执行，否则仅预览")
    p_assets_migrate.set_defaults(func=cmd_assets_migrate)
    p_assets_manifest = p_assets_sub.add_parser("manifest", help="导出素材清单")
    p_assets_manifest.set_defaults(func=cmd_assets_manifest)
    p_assets_audit = p_assets_sub.add_parser("audit-visual", help="CLIP视觉质量审计")
    p_assets_audit.add_argument("--library", default="production", choices=["production","reference","rejected","all"], help="库类型")
    p_assets_audit.add_argument("--asset-domain", default="", help="限定素材域")
    p_assets_audit.add_argument("--apply", action="store_true", help="将审计结果写入索引")
    p_assets_audit.set_defaults(func=cmd_assets_audit_visual)
    p_assets_reject = p_assets_sub.add_parser("reject", help="手动拒绝/拉黑素材")
    p_assets_reject.add_argument("--path", required=True, help="素材路径")
    p_assets_reject.add_argument("--reason", default="wrong_domain", help="拒绝原因")
    p_assets_reject.set_defaults(func=cmd_assets_reject)
    p_assets_ingest = p_assets_sub.add_parser("ingest", help="自动识别分类入库")
    p_assets_ingest.add_argument("--from", "--from-dir", dest="from_dir", default="assets/inbox", help="输入目录")
    p_assets_ingest.add_argument("--dry-run", action="store_true", default=True, help="仅预览，不移动文件")
    p_assets_ingest.add_argument("--apply", action="store_false", dest="dry_run", help="执行入库")
    p_assets_ingest.add_argument("--mode", default="copy", choices=["copy", "move"], help="copy=复制, move=移动")
    p_assets_ingest.add_argument("--target-library", default="auto", choices=["auto", "production", "reference", "rejected"], help="目标库类型")
    p_assets_ingest.add_argument("--min-score", type=float, default=0.25, help="最低CLIP置信度")
    p_assets_ingest.add_argument("--no-strict-quality", action="store_true", help="关闭严格质检")
    p_assets_ingest.add_argument("--no-report", action="store_true", help="不生成报告")
    p_assets_ingest.set_defaults(func=cmd_assets_ingest)

    p_ref = sub.add_parser("reference", help="参考素材管理")
    p_ref_sub = p_ref.add_subparsers(dest="action")
    p_ref_add = p_ref_sub.add_parser("add", help="添加参考视频")
    p_ref_add.add_argument("--video", required=True, help="视频路径")
    p_ref_add.add_argument("--platform", default="douyin", help="来源平台")
    p_ref_add.add_argument("--purpose", default="analysis_only", help="用途")
    p_ref_add.set_defaults(func=cmd_reference_add)

    p_analyze = sub.add_parser("analyze", help="AI拆解分析视频")
    p_analyze.add_argument("--input", "-i", required=True, help="视频文件路径")
    p_analyze.add_argument("--output", "-o", default="", help="报告输出目录")
    p_analyze.add_argument("--fast", action="store_true", help="快速模式（跳过Whisper和demucs）")
    p_analyze.add_argument("--content-domain", default=None,
                           choices=["travel_scenery", "short_drama", "fitness", "product_showcase"],
                           help="显式声明内容领域（写入 domain_assignment）")
    p_analyze.set_defaults(func=cmd_analyze)

    p_rewrite = sub.add_parser("rewrite", help="智能洗稿重构")
    p_rewrite.add_argument("--analysis", "-a", required=True, help="拆解报告JSON路径")
    p_rewrite.add_argument("--output", "-o", default="", help="分镜表输出名称（保存到 outputs/storyboards/）")
    p_rewrite.add_argument("--nick", default="科技数码", help="内容领域（如: 短剧解说 / 科技数码 / 文旅宣传）")
    p_rewrite.add_argument("--style", default="口语化", help="文案风格（如: 口语化 / 专业感 / 幽默）")
    p_rewrite.add_argument("--no-assets", action="store_true", help="禁用素材自动匹配")
    p_rewrite.add_argument("--asset-domain", default="", choices=["", "short_drama", "fitness", "scenery"], help="限定素材域（默认从 --nick 自动推断）")
    p_rewrite.add_argument("--rewrite-mode", default="rule", choices=["rule", "llm", "original", "hybrid"], help="文案改写模式")
    p_rewrite.add_argument("--mode", default="", choices=["", "short_drama_commentary", "raw_mix", "marketing_mix", "travel_scenery_mix"], help="创作模式预设")
    p_rewrite.add_argument("--prefer-tag", default="", help="优先标签（逗号分隔）")
    p_rewrite.add_argument("--exclude-tag", default="", help="排除标签（逗号分隔）")
    p_rewrite.add_argument("--hard-subtitle-policy", default="keep", choices=["keep", "reject", "cover"], help="硬字幕策略")
    p_rewrite.set_defaults(func=cmd_rewrite)

    p_edit = sub.add_parser("edit", help="视频合成")
    p_edit.add_argument("--storyboard", "-s", required=True, help="分镜表JSON路径")
    p_edit.add_argument("--output", "-o", default="", help="输出目录")
    p_edit.add_argument("--engine", default="moviepy", choices=["moviepy", "jianying"], help="剪辑引擎")
    p_edit.add_argument("--dry-run", action="store_true", help="仅检查素材和配置，不实际渲染")
    p_edit.add_argument("--preview", action="store_true", help="预览模式：480p 低分辨率快速合成")
    p_edit.add_argument("--use-assets", action="store_true", help="合成前搜索素材库并自动填入 asset_path")
    p_edit.add_argument("--asset-domain", default="", choices=["", "short_drama", "fitness", "scenery"], help="限定补齐素材域")
    p_edit.add_argument("--audio-policy", default="mute_assets", choices=["mute_assets", "keep_assets", "duck_assets", "voiceover"], help="音频策略")
    p_edit.add_argument("--bgm-volume", type=float, default=0.0, help="BGM音量 (0.0=自动, 0.08-0.25推荐)")
    p_edit.add_argument("--subtitle-mode", default="generated", choices=["generated", "source", "none"], help="字幕模式")
    p_edit.add_argument("--subtitle-policy", default="auto", choices=["auto", "force", "none", "cover_source", "cover_source_compact", "cover_source_full", "cover_source_aggressive", "top_title"], help="字幕叠加策略")
    p_edit.add_argument("--mode", default="", choices=["", "short_drama_commentary", "raw_mix", "marketing_mix", "travel_scenery_mix"], help="创作模式预设")
    p_edit.add_argument("--fit-mode", default="auto", choices=["auto", "cover_crop", "cover_crop_safe", "contain_blur", "contain_black"], help="画面适配模式")
    p_edit.add_argument("--transition-strength", default="normal", choices=["subtle", "normal", "strong"], help="转场强度")
    p_edit.add_argument("--strict-asset-quality", action="store_true", help="严格素材质量：禁用flagged素材")
    p_edit.add_argument("--allow-flagged-assets", action="store_true", help="允许使用flagged素材（覆盖strict模式）")
    p_edit.add_argument("--voiceover-file", default="", help="旁白音轨文件路径")
    p_edit.add_argument("--hard-subtitle-policy", default="", choices=["", "reject", "cover", "keep"], help="硬字幕策略")
    p_edit.add_argument("--motion-strength", default="", choices=["", "none", "subtle", "normal"], help="运镜强度")
    p_edit.add_argument("--quality-profile", default="quick_preview", choices=["quick_preview", "review", "final"], help="导出质量预设")
    p_edit.add_argument("--allow-placeholders", action="store_true", help="允许纯色占位")
    p_edit.set_defaults(func=cmd_edit)

    p_publish = sub.add_parser("publish", help="发布视频到平台")
    p_publish.add_argument("--platform", "-p", required=True, choices=["xiaohongshu", "douyin"])
    p_publish.add_argument("--title", "-t", required=True, help="发布标题")
    p_publish.add_argument("--content", "-c", default="", help="正文内容")
    p_publish.add_argument("--video", "-v", default="", help="视频文件路径")
    p_publish.add_argument("--tags", default="", help="标签，逗号分隔")
    p_publish.set_defaults(func=cmd_publish)

    p_monitor = sub.add_parser("monitor", help="拉取表现数据并生成报告")
    p_monitor.add_argument("--report", action="store_true", default=True, help="生成综合报告")
    p_monitor.add_argument("--radar", default="", help="生成雷达图HTML路径")
    p_monitor.set_defaults(func=cmd_monitor)

    p_ad = sub.add_parser("ad", help="广告投放管理")
    p_ad.add_argument("action", choices=["create", "start", "stop", "pause", "stats", "analyze", "suggest"])
    p_ad.add_argument("--platform", "-p", default="xiaohongshu", choices=["xiaohongshu", "douyin"])
    p_ad.add_argument("--post-id", default="", help="帖子ID（create操作需要）")
    p_ad.add_argument("--campaign-id", default="", help="广告计划ID（start/stop/pause/stats需要）")
    p_ad.add_argument("--budget", type=float, default=100.0, help="日预算（元）")
    p_ad.add_argument("--bid", type=float, default=0.5, help="出价（元）")
    p_ad.add_argument("--target", default="engagement", choices=["engagement", "exposure", "follower"], help="优化目标")
    p_ad.add_argument("--days", type=int, default=7, help="投放天数")
    p_ad.add_argument("--budget-plan", type=float, default=0, help="预算规划总额（analyze操作）")
    p_ad.set_defaults(func=cmd_ad)

    p_web = sub.add_parser("web", help="启动 Web UI")
    p_web.add_argument("--port", type=int, default=8501)
    p_web.set_defaults(func=cmd_web)

    p_sb = sub.add_parser("storyboard", help="分镜表工具")
    p_sb_sub = p_sb.add_subparsers(dest="action")
    p_sb_inspect = p_sb_sub.add_parser("inspect", help="查看分镜表详情")
    p_sb_inspect.add_argument("--storyboard", "-s", required=True, help="分镜表JSON路径")
    p_sb_inspect.set_defaults(func=cmd_storyboard_inspect)
    p_sb_lint = p_sb_sub.add_parser("lint", help="检查分镜表质量")
    p_sb_lint.add_argument("--storyboard", "-s", required=True, help="分镜表JSON路径")
    p_sb_lint.set_defaults(func=cmd_storyboard_lint)

    p_bp = sub.add_parser("blueprint", help="爆款视频蓝图")
    p_bp_sub = p_bp.add_subparsers(dest="action")
    p_bp_extract = p_bp_sub.add_parser("extract", help="从 analysis report 提取参考蓝图")
    p_bp_extract.add_argument("--report", "-r", required=True, help="分析报告 JSON 路径")
    p_bp_extract.add_argument("--output", "-o", required=True, help="输出蓝图 JSON 路径")
    p_bp_extract.set_defaults(func=cmd_blueprint_extract)
    p_bp_validate = p_bp_sub.add_parser("validate", help="验证蓝图 JSON")
    p_bp_validate.add_argument("--input", "-i", required=True, help="蓝图 JSON 路径")
    p_bp_validate.set_defaults(func=cmd_blueprint_validate)
    p_bp_inspect = p_bp_sub.add_parser("inspect", help="查看蓝图概要")
    p_bp_inspect.add_argument("--input", "-i", required=True, help="蓝图 JSON 路径")
    p_bp_inspect.set_defaults(func=cmd_blueprint_inspect)
    p_bp_map = p_bp_sub.add_parser("map-script", help="将脚本映射到蓝图时间轴")
    p_bp_map.add_argument("--blueprint", "-b", required=True, help="参考蓝图 JSON 路径")
    p_bp_map.add_argument("--script", "-s", required=True, help="脚本 JSON 或 TXT 路径")
    p_bp_map.add_argument("--output", "-o", required=True, help="输出映射蓝图 JSON 路径")
    p_bp_map.add_argument("--chars-per-second", type=float, default=None, help="语速覆盖")
    p_bp_map.set_defaults(func=cmd_blueprint_map_script)
    p_bp_vmap = p_bp_sub.add_parser("validate-mapping", help="验证映射蓝图")
    p_bp_vmap.add_argument("--input", "-i", required=True, help="映射蓝图 JSON 路径")
    p_bp_vmap.add_argument("--blueprint", "-b", default=None, help="参考蓝图（可选交叉验证）")
    p_bp_vmap.set_defaults(func=cmd_blueprint_validate_mapping)
    p_bp_imap = p_bp_sub.add_parser("inspect-mapping", help="查看映射蓝图概要")
    p_bp_imap.add_argument("--input", "-i", required=True, help="映射蓝图 JSON 路径")
    p_bp_imap.set_defaults(func=cmd_blueprint_inspect_mapping)
    p_bp_ts = p_bp_sub.add_parser("to-storyboard", help="映射蓝图 → 分镜表")
    p_bp_ts.add_argument("--mapping", "-m", required=True, help="映射蓝图 JSON 路径")
    p_bp_ts.add_argument("--blueprint", "-b", required=True, help="参考蓝图 JSON 路径")
    p_bp_ts.add_argument("--output", "-o", required=True, help="输出分镜表 JSON 路径")
    p_bp_ts.set_defaults(func=cmd_blueprint_to_storyboard)
    p_bp_vsb = p_bp_sub.add_parser("validate-storyboard-adapter", help="验证适配器生成的分镜表")
    p_bp_vsb.add_argument("--input", "-i", required=True, help="分镜表 JSON 路径")
    p_bp_vsb.add_argument("--mapping", "-m", default=None, help="映射蓝图 JSON（可选交叉验证）")
    p_bp_vsb.add_argument("--blueprint", "-b", default=None, help="参考蓝图 JSON（可选交叉验证）")
    p_bp_vsb.set_defaults(func=cmd_blueprint_validate_storyboard)
    p_bp_rd = p_bp_sub.add_parser("retrieval-dry-run", help="检索预演（不写回素材路径）")
    p_bp_rd.add_argument("--storyboard", "-s", required=True, help="分镜表 JSON 路径")
    p_bp_rd.add_argument("--top-k", type=int, default=5, help="每镜头候选数上限")
    p_bp_rd.add_argument("--output", "-o", required=True, help="输出检索计划 JSON 路径")
    p_bp_rd.add_argument("--asset-root", default=None, help="素材根目录（隔离模式）")
    p_bp_rd.add_argument("--asset-metadata-root", default=None, help="元数据索引根目录（隔离模式）")
    p_bp_rd.add_argument("--asset-db", default=None, help="保留参数，当前检索后端不支持；传入时退出码为2")
    p_bp_rd.add_argument("--no-production-fallback", action="store_true",
                         help="禁止回退到生产素材池")
    p_bp_rd.set_defaults(func=cmd_blueprint_retrieval_dry_run)
    p_bp_vrp = p_bp_sub.add_parser("validate-retrieval-plan", help="验证检索计划")
    p_bp_vrp.add_argument("--input", "-i", required=True, help="检索计划 JSON 路径")
    p_bp_vrp.add_argument("--asset-metadata-root", default=None, help="元数据索引根目录（隔离模式）")
    p_bp_vrp.add_argument("--no-production-fallback", action="store_true",
                          help="禁止回退到生产索引")
    p_bp_vrp.set_defaults(func=cmd_blueprint_validate_retrieval_plan)
    p_bp_ba = p_bp_sub.add_parser("bind-assets", help="绑定候选素材到分镜表")
    p_bp_ba.add_argument("--storyboard", "-s", required=True, help="蓝图分镜表 JSON")
    p_bp_ba.add_argument("--retrieval-plan", "-p", required=True, help="检索计划 JSON")
    p_bp_ba.add_argument("--output", "-o", required=True, help="输出绑定分镜表 JSON")
    p_bp_ba.add_argument("--strict", action="store_true", help="严格模式（无候选则 BLOCKED）")
    p_bp_ba.set_defaults(func=cmd_blueprint_bind_assets)
    p_bp_vbs = p_bp_sub.add_parser("validate-bound-storyboard", help="验证绑定分镜表")
    p_bp_vbs.add_argument("--input", "-i", required=True, help="绑定分镜表 JSON")
    p_bp_vbs.add_argument("--storyboard", "-s", default=None, help="原蓝图分镜表（交叉验证）")
    p_bp_vbs.add_argument("--retrieval-plan", "-p", default=None, help="检索计划（交叉验证）")
    p_bp_vbs.set_defaults(func=cmd_blueprint_validate_bound_storyboard)
    p_bp_rb = p_bp_sub.add_parser("render-bound", help="渲染绑定分镜表为预览视频")
    p_bp_rb.add_argument("--bound-storyboard", "-s", required=True, help="绑定分镜表 JSON")
    p_bp_rb.add_argument("--output", "-o", required=True, help="输出视频路径")
    p_bp_rb.add_argument("--quality", default="quick_preview",
                         choices=["quick_preview", "review", "final"],
                         help="质量预设")
    p_bp_rb.add_argument("--manifest", "-m", default=None, help="渲染清单输出路径")
    p_bp_rb.add_argument("--retrieval-plan", "-p", default=None, help="检索计划（交叉验证）")
    p_bp_rb.add_argument("--source-storyboard", default=None, help="原始分镜表（交叉验证）")
    p_bp_rb.set_defaults(func=cmd_blueprint_render_bound)
    p_bp_vrm = p_bp_sub.add_parser("validate-render-manifest", help="验证渲染清单")
    p_bp_vrm.add_argument("--input", "-i", required=True, help="Render Manifest JSON 路径")
    p_bp_vrm.set_defaults(func=cmd_blueprint_validate_render_manifest)
    p_bp_pj = p_bp_sub.add_parser("plan-job", help="生成生产作业计划（仅干运行）")
    p_bp_pj.add_argument("--report", "-r", required=True, help="分析报告 JSON 路径")
    p_bp_pj.add_argument("--script", "-s", required=True, help="脚本输入 JSON 或 TXT 路径")
    p_bp_pj.add_argument("--content-domain", required=True,
                         choices=["travel_scenery", "short_drama", "fitness", "product_showcase"],
                         help="内容领域")
    p_bp_pj.add_argument("--output-root", "-o", required=True, help="输出根目录")
    p_bp_pj.add_argument("--quality", default="quick_preview",
                         choices=["quick_preview", "review", "final"], help="质量预设")
    p_bp_pj.add_argument("--strict", action="store_true", help="严格素材绑定")
    p_bp_pj.add_argument("--source-video", default="", help="来源视频（可选）")
    p_bp_pj.add_argument("--plan-output", default=None, help="计划副本路径（可选）")
    p_bp_pj.set_defaults(func=cmd_blueprint_plan_job)
    p_bp_vjp = p_bp_sub.add_parser("validate-job-plan", help="验证生产作业计划")
    p_bp_vjp.add_argument("--input", "-i", required=True, help="Job Plan JSON 路径")
    p_bp_vjp.set_defaults(func=cmd_blueprint_validate_job_plan)
    p_bp_ijp = p_bp_sub.add_parser("inspect-job-plan", help="查看生产作业计划概要")
    p_bp_ijp.add_argument("--input", "-i", required=True, help="Job Plan JSON 路径")
    p_bp_ijp.set_defaults(func=cmd_blueprint_inspect_job_plan)
    p_bp_rj = p_bp_sub.add_parser("run-job", help="执行Job Plan（逐阶段运行）")
    p_bp_rj.add_argument("--plan", "-p", required=True, help="Job Plan JSON 路径")
    p_bp_rj.add_argument("--stop-after", default="manifest_validation",
                         choices=["blueprint_extract", "script_mapping",
                                  "storyboard_adapter", "retrieval_plan", "asset_binding",
                                  "bound_render", "manifest_validation"],
                         help="在此阶段后停止（默认: manifest_validation）")
    p_bp_rj.add_argument("--state-output", default=None, help="状态文件输出路径（可选）")
    p_bp_rj.add_argument("--force-new-runtime", action="store_true", help="强制创建新运行时（不resume）")
    p_bp_rj.set_defaults(func=cmd_blueprint_run_job)
    p_bp_rsj = p_bp_sub.add_parser("resume-job", help="断点续跑Job")
    p_bp_rsj.add_argument("--state", "-s", required=True, help="job_state.json 路径")
    p_bp_rsj.add_argument("--stop-after", default="manifest_validation",
                          choices=["blueprint_extract", "script_mapping",
                                   "storyboard_adapter", "retrieval_plan", "asset_binding",
                                   "bound_render", "manifest_validation"])
    p_bp_rsj.set_defaults(func=cmd_blueprint_resume_job)
    p_bp_js = p_bp_sub.add_parser("job-status", help="查看Job运行状态")
    p_bp_js.add_argument("--state", "-s", required=True, help="job_state.json 路径")
    p_bp_js.add_argument("--json", action="store_true", help="JSON格式输出")
    p_bp_js.set_defaults(func=cmd_blueprint_job_status)
    p_bp_vjs = p_bp_sub.add_parser("validate-job-state", help="验证Job运行时状态")
    p_bp_vjs.add_argument("--input", "-i", required=True, help="job_state.json 路径")
    p_bp_vjs.set_defaults(func=cmd_blueprint_validate_job_state)

    # Phase 2.5.1: Trend Intelligence Agent
    p_trend = sub.add_parser("trend", help="热点趋势采集")
    p_trend_sub = p_trend.add_subparsers(dest="action")
    p_trend_collect = p_trend_sub.add_parser("collect", help="采集热点内容")
    p_trend_collect.add_argument("--output", "-o", default=None, help="JSON 输出路径")
    p_trend_collect.set_defaults(func=_cmd_trend_collect)
    p_trend_list = p_trend_sub.add_parser("list", help="列出已采集热点")
    p_trend_list.add_argument("--limit", "-n", type=int, default=20, help="显示条数")
    p_trend_list.set_defaults(func=_cmd_trend_list)

    # Phase 2.5.2: Viral Analysis Agent
    p_viral = sub.add_parser("viral", help="爆款分析")
    p_viral_sub = p_viral.add_subparsers(dest="action")
    p_viral_analyze = p_viral_sub.add_parser("analyze", help="分析热点爆款潜力")
    p_viral_analyze.add_argument("--output", "-o", default=None, help="报告输出目录")
    p_viral_analyze.set_defaults(func=_cmd_viral_analyze)

    # Phase 2.5.3: Deconstruction Agent
    p_decon = sub.add_parser("deconstruct", help="爆款拆解")
    p_decon_sub = p_decon.add_subparsers(dest="action")
    p_decon_analyze = p_decon_sub.add_parser("analyze", help="拆解爆款内容结构")
    p_decon_analyze.add_argument("--output", "-o", default=None, help="报告输出目录")
    p_decon_analyze.set_defaults(func=_cmd_deconstruct_analyze)

    # Phase 2.5.4: Intelligence Agent
    p_intel = sub.add_parser("intelligence", help="内容策略")
    p_intel_sub = p_intel.add_subparsers(dest="action")
    p_intel_analyze = p_intel_sub.add_parser("analyze", help="生成内容策略报告")
    p_intel_analyze.add_argument("--output", "-o", default=None, help="报告输出目录")
    p_intel_analyze.set_defaults(func=_cmd_intelligence_analyze)

    # Phase 2.5.5: Memory Agent
    p_mem = sub.add_parser("memory", help="内容记忆库")
    p_mem_sub = p_mem.add_subparsers(dest="action")
    p_mem_build = p_mem_sub.add_parser("build", help="构建内容记忆索引")
    p_mem_build.add_argument("--force", action="store_true", help="强制重建")
    p_mem_build.add_argument("--output", "-o", default=None, help="JSON导出路径")
    p_mem_build.set_defaults(func=_cmd_memory_build)
    p_mem_search = p_mem_sub.add_parser("search", help="搜索内容记忆")
    p_mem_search.add_argument("--keyword", "-k", required=True, help="搜索关键词")
    p_mem_search.add_argument("--limit", "-n", type=int, default=20, help="返回条数")
    p_mem_search.add_argument("--output", "-o", default=None, help="结果导出路径")
    p_mem_search.set_defaults(func=_cmd_memory_search)

    # Phase 2.6: Script Generation Agent
    p_scr = sub.add_parser("script", help="脚本生成")
    p_scr_sub = p_scr.add_subparsers(dest="action")
    p_scr_gen = p_scr_sub.add_parser("generate", help="生成短视频脚本")
    p_scr_gen.add_argument("--keyword", "-k", default=None, help="记忆搜索关键词")
    p_scr_gen.add_argument("--category", "-c", default=None, help="内容类别")
    p_scr_gen.add_argument("--hook", default=None, help="钩子类型")
    p_scr_gen.add_argument("--memory-limit", type=int, default=5, help="记忆检索条数")
    p_scr_gen.add_argument("--output", "-o", default=None, help="输出目录")
    p_scr_gen.set_defaults(func=_cmd_script_generate)
    p_scr_opt = p_scr_sub.add_parser("optimize", help="生成并优化脚本")
    p_scr_opt.add_argument("--keyword", "-k", default=None, help="记忆搜索关键词")
    p_scr_opt.add_argument("--category", "-c", default=None, help="内容类别")
    p_scr_opt.add_argument("--hook", default=None, help="钩子类型")
    p_scr_opt.add_argument("--memory-limit", type=int, default=5, help="记忆检索条数")
    p_scr_opt.add_argument("--rounds", "-r", type=int, default=3, help="最大优化轮数")
    p_scr_opt.add_argument("--output", "-o", default=None, help="输出目录")
    p_scr_opt.set_defaults(func=_cmd_script_optimize)

    p_health = sub.add_parser("health", help="系统健康检查")
    p_health.set_defaults(func=cmd_health)

    p_video = sub.add_parser("video", help="视频工具")
    p_video_sub = p_video.add_subparsers(dest="action")
    p_video_probe = p_video_sub.add_parser("probe", help="查看视频信息")
    p_video_probe.add_argument("--input", "-i", required=True, help="视频文件路径")
    p_video_probe.set_defaults(func=cmd_video_probe)
    # Phase 2.7: Video Understanding
    p_video_analyze = p_video_sub.add_parser("analyze", help="分析视频制作规律")
    p_video_analyze.add_argument("--input", "-i", required=True, help="视频文件路径")
    p_video_analyze.add_argument("--output", "-o", default=None, help="输出目录")
    p_video_analyze.set_defaults(func=_cmd_video_analyze)

    p_tts = sub.add_parser("tts", help="TTS 语音合成")
    p_tts_sub = p_tts.add_subparsers(dest="action")
    p_tts_synth = p_tts_sub.add_parser("synth", help="从 storyboard 合成旁白音轨")
    p_tts_synth.add_argument("--storyboard", "-s", required=True, help="分镜表 JSON 路径")
    p_tts_synth.add_argument("--output", "-o", default="", help="输出 mp3 路径")
    p_tts_synth.add_argument("--voice", default="zh-CN-XiaoxiaoNeural", help="edge-tts 语音名")
    p_tts_synth.set_defaults(func=cmd_tts_synth)

    # Phase 2.8A: Agent-to-Blueprint Bridge
    from src.orchestration.agent_blueprint.cli import register_agent_job_commands
    register_agent_job_commands(sub)

    p_pipeline = sub.add_parser("pipeline", help="一键式创作管线")
    p_pipeline_sub = p_pipeline.add_subparsers(dest="action")
    p_pipe_make = p_pipeline_sub.add_parser("make", help="执行完整管线")
    p_pipe_make.add_argument("--mode", "-m", default="raw_mix", choices=["short_drama_commentary", "raw_mix", "marketing_mix", "travel_scenery_mix"], help="创作模式")
    p_pipe_make.add_argument("--report", default="", help="分析报告路径")
    p_pipe_make.add_argument("--output-name", default="demo", help="输出名称")
    p_pipe_make.add_argument("--quality-profile", default="quick_preview", choices=["quick_preview", "review", "final"], help="导出质量预设")
    p_pipe_make.add_argument("--allow-placeholders", action="store_true", help="允许纯色占位")
    p_pipe_make.set_defaults(func=cmd_pipeline_make)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
    else:
        try:
            args.func(args)
        except SystemExit:
            raise
        except Exception as exc:
            print(f"[FATAL] {exc}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    sys.exit(main())
