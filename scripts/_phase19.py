"""Phase 1.9: quality control fixes."""
import pathlib

# === 1. compose.py — fit_mode + strong transition ===
p = pathlib.Path("src/editor/compose.py")
c = p.read_text("utf-8")

# Add fit_mode param
c = c.replace(
    'subtitle_policy: str = "auto",\n        expected_duration: float = 0.0,',
    'subtitle_policy: str = "auto",\n        fit_mode: str = "auto",\n        expected_duration: float = 0.0,')

# Store fit_mode
c = c.replace(
    'self._subtitle_policy = subtitle_policy',
    'self._subtitle_policy = subtitle_policy\n        self._fit_mode = fit_mode')

# Replace direct resize with fit function
c = c.replace(
    '# -- Resize --\n        clip = clip.resize(newsize=target_resolution)',
    '# Phase 1.9: fit mode instead of direct stretch\n        sw, sh = clip.size\n        tw, th = target_resolution\n        clip = self._fit_to_canvas(clip, sw, sh, tw, th)')

# Fix per-shot normalize
c = c.replace(
    'if (actual_w, actual_h) != (target_w, target_h):\n            clip = clip.resize(newsize=(target_w, target_h))',
    'if (actual_w, actual_h) != (target_w, target_h):\n            clip = self._fit_to_canvas(clip, actual_w, actual_h, target_w, target_h)')

# Add _fit_to_canvas method before _load_asset
fit_method = '''
    def _fit_to_canvas(self, clip, sw, sh, tw, th):
        """Phase 1.9: fit clip to target canvas without stretching."""
        from moviepy.editor import CompositeVideoClip as CVC, ColorClip
        mode = self._fit_mode
        # Determine aspect ratio
        is_landscape = sw > sh * 1.2 if sw > 0 and sh > 0 else False
        effective_mode = mode
        if mode == "auto":
            effective_mode = "contain_blur" if is_landscape else "cover_crop"
        if effective_mode == "contain_black":
            scale = min(tw / max(sw, 1), th / max(sh, 1))
            nw, nh = int(sw * scale), int(sh * scale)
            nw -= nw % 2; nh -= nh % 2
            bg = ColorClip((tw, th), color=(0,0,0)).set_duration(clip.duration or 1)
            fg = clip.resize(newsize=(nw, nh)).set_position("center")
            return CVC([bg, fg])
        elif effective_mode == "contain_blur":
            try:
                from PIL import Image, ImageFilter
                bg = clip.resize(newsize=(tw, th))
                bg = bg.fl_image(lambda f: Image.fromarray(f).filter(ImageFilter.GaussianBlur(20)).__array__())
            except Exception:
                bg = ColorClip((tw, th), color=(10,10,20)).set_duration(clip.duration or 1)
            scale = min(tw / max(sw, 1), th / max(sh, 1))
            nw, nh = int(sw * scale), int(sh * scale)
            nw -= nw % 2; nh -= nh % 2
            fg = clip.resize(newsize=(nw, nh)).set_position("center")
            return CVC([bg, fg])
        else:  # cover_crop
            scale = max(tw / max(sw, 1), th / max(sh, 1))
            nw, nh = int(sw * scale), int(sh * scale)
            nw -= nw % 2; nh -= nh % 2
            clip = clip.resize(newsize=(nw, nh))
            x = (nw - tw) // 2; y = (nh - th) // 2
            return clip.crop(x1=x, y1=y, x2=x+tw, y2=y+th)

    '''
c = c.replace('\n    def _load_asset(', fit_method + '\n    def _load_asset(')
p.write_text(c, "utf-8")
print("1. compose.py OK")

# === 2. searcher.py — strong exclude ===
p = pathlib.Path("src/assets/searcher.py")
c = p.read_text("utf-8")

# Expand FORBIDDEN keywords in exclude_domain filter
old_kw = 'FORBIDDEN_KW = ["fitness", "gym", "workout", "train", "training",\n                          "muscle", "body", "scenery", "landscape", "dscf", "example"]'
# Already done in earlier edit? Let me check what we have now
idx = c.find("FORBIDDEN_KW")
if idx < 0:
    # Find the exclude section and update it
    old_excl = '''            name_lower = Path(asset.file_path).stem.lower()
            if any(kw in name_lower for kw in ["fitness", "gym", "train", "workout", "dscf", "example"]):
                excluded = True'''
    new_excl = '''            name_lower = Path(asset.file_path).stem.lower()
            FORBIDDEN_KW = ["fitness", "gym", "workout", "train", "training",
                          "muscle", "body", "scenery", "landscape", "dscf", "example"]
            if any(kw in name_lower or kw in pnorm for kw in FORBIDDEN_KW):
                excluded = True'''
    c = c.replace(old_excl, new_excl)
    p.write_text(c, "utf-8")
print("2. searcher.py OK")

# === 3. storyboard.py — display_subtitle <= 16 chars ===
p = pathlib.Path("src/rewriter/storyboard.py")
c = p.read_text("utf-8")
c = c.replace('getattr(s, "scene_description", "")[:20]', 'getattr(s, "scene_description", "")[:16]')
c = c.replace('"subtitle_text": getattr(s, "scene_description", ""),', '"subtitle_text": getattr(s, "scene_description", "")[:16],')
p.write_text(c, "utf-8")
print("3. storyboard.py OK")

# === 4. run.py — lint check display_subtitle ===
p = pathlib.Path("run.py")
c = p.read_text("utf-8")
old_lint = 'long_sub = [s for s in shots if len(s.get("subtitle_text", s.get("subtitle", s.get("scene_description", "")))) > 24]'
new_lint = 'long_sub = [s for s in shots if len(s.get("display_subtitle", s.get("subtitle_text", ""))) > 16]'
c = c.replace(old_lint, new_lint)
old_msg = 'issues.append(f"subtitle >24 chars: {len(long_sub)} shots")'
new_msg = 'issues.append(f"display_subtitle >16 chars: {len(long_sub)} shots")'
c = c.replace(old_msg, new_msg)
p.write_text(c, "utf-8")
print("4. run.py OK")

# === 5. pipeline.py — pass fit_mode ===
p = pathlib.Path("src/editor/pipeline.py")
c = p.read_text("utf-8")
c = c.replace(
    'subtitle_policy: str = "auto",\n    progress_callback',
    'subtitle_policy: str = "auto",\n    fit_mode: str = "auto",\n    progress_callback')
c = c.replace(
    'subtitle_policy=subtitle_policy,\n            expected_duration=total_dur,',
    'subtitle_policy=subtitle_policy,\n            fit_mode=fit_mode,\n            expected_duration=total_dur,')
p.write_text(c, "utf-8")
print("5. pipeline.py OK")

print("\nALL DONE")
