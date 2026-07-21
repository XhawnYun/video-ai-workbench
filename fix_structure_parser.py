import re
from pathlib import Path

file_path = Path(r"D:\video-ai-workbench\src\rewriter\structure_parser.py")
content = file_path.read_text(encoding="utf-8")

# 替换 models_v2 为 data_models
content = content.replace("from .models_v2 import", "from .data_models import")
content = content.replace("from .models_v2", "from .data_models")

# 注意：structure_parser 还使用了 model_adapter 中的 explosive_list_to_viral_report
# 这个适配器已经可以正常工作，因为它也从 data_models 导入了

file_path.write_text(content, encoding="utf-8")
print("[OK] structure_parser.py 导入已修复")

# 检查是否还有其他文件引用了 models_v2
src_dir = Path(r"D:\video-ai-workbench\src")
for py_file in src_dir.rglob("*.py"):
    if py_file.name == "__init__.py":
        continue
    content = py_file.read_text(encoding="utf-8")
    if "models_v2" in content and "data_models" not in content:
        print(f"[WARN] {py_file.relative_to(src_dir)} 仍引用 models_v2")
    elif "models_v2" in content and "data_models" in content:
        print(f"[OK] {py_file.relative_to(src_dir)} 已包含 data_models")
