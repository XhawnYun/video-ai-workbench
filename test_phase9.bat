@echo off
REM ============================================================
REM   第九阶段测试 — 剪辑节奏分析 + 报告生成 + 全流程
REM   在 PowerShell 中运行：.\test_phase9.bat
REM ============================================================
chcp 65001 >nul

cd /d "D:\video-ai-workbench"

REM ── 初始化环境（确保 D 盘缓存/临时目录等环境变量生效）──
call .\activate_env.bat
echo.

REM ── Step 1: 场景检测 ──
echo [1/3] 场景检测...
python -m src.analyzer.scene --input outputs/test_video.mp4 --output outputs/test_scenes.json
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] 场景检测失败
    exit /b 1
)
echo [PASS] 场景检测完成 -> outputs/test_scenes.json

REM ── Step 2: 剪辑节奏分析 ──
echo [2/3] 剪辑节奏分析...
python -m src.analyzer.editing --input outputs/test_video.mp4 --scenes outputs/test_scenes.json --output outputs/test_editing.json
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] 剪辑节奏分析失败
    exit /b 1
)
echo [PASS] 剪辑节奏分析完成 -> outputs/test_editing.json

REM ── Step 3: 全流程报告生成（跳过音频转写）──
echo [3/3] 全流程报告生成...
python -m src.analyzer.run --input outputs/test_video.mp4 --skip-whisper --skip-demucs
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] 全流程报告生成失败
    exit /b 1
)
echo [PASS] 全流程报告生成完成

echo.
echo ============================================================
echo   第九阶段全部测试通过，报告已生成！
echo ============================================================
echo.
echo   输出文件：
echo     outputs/test_scenes.json
echo     outputs/test_editing.json
echo     outputs/reports/test_video_report.json
echo     outputs/reports/test_video_report.html
echo     outputs/reports/test_video_radar.html
echo     outputs/reports/test_video_radar.png
echo ============================================================
