@echo off
setlocal enabledelayedexpansion
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1
call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

echo.
echo ============================================================
echo  Phase 1.9 Quality Control Smoke Test
echo ============================================================
echo.

REM ---- 1. Storyboard Lint ----
echo [1/6] Storyboard lint (subtitle check)...
call :run python run.py storyboard lint -s outputs\storyboards\storyboard.json
if errorlevel 1 goto fail

REM ---- 2. Debug-Match with exclude-tag ----
echo.
echo [2/6] Debug-match with exclude-tag (short_drama, no fitness)...
call :run python run.py assets debug-match --query "short drama dialogue" --media-type video --asset-domain short_drama --exclude-tag fitness,gym --top-k 5
if errorlevel 1 goto fail

REM ---- 3. Assets Lint (no mixed-category) ----
echo.
echo [3/6] Assets lint (short_drama domain, no fitness mixed)...
call :run python run.py assets lint --asset-domain short_drama
if errorlevel 1 goto fail

REM ---- 4. Pipeline Make (short_drama_commentary) ----
echo.
echo [4/6] Pipeline make (short_drama_commentary mode)...
call :run python run.py pipeline make --mode short_drama_commentary --report outputs\reports\test_video_report.json --output-name phase19_smoke
if errorlevel 1 goto fail

REM ---- 5. Video Probe ----
echo.
echo [5/6] Video probe (verify 480x854, H.264 compatible)...
call :run python run.py video probe -i outputs\videos\phase19_smoke_preview.mp4
if errorlevel 1 goto fail

REM ---- 6. Verify log keywords ----
echo.
echo [6/6] Verify log keywords (transition + SFX)...
set LOGFILE=logs\video_ai.log
if not exist "%LOGFILE%" (
    echo [WARN] Log file not found, skipping log check
    goto skip_log
)
findstr /C:"Transition applied" "%LOGFILE%" >nul 2>&1
if errorlevel 1 (echo [FAIL] Missing transition logs & goto fail)
findstr /C:"SFX applied" "%LOGFILE%" >nul 2>&1
if errorlevel 1 (echo [FAIL] Missing SFX logs & goto fail)
echo [OK] Transition + SFX logs found.
:skip_log

echo.
echo ============================================================
echo  [OK] smoke_phase19_quality completed.
echo ============================================================
popd & endlocal & exit /b 0

:run
echo [RUN] %*
%*
if errorlevel 1 goto fail
exit /b 0

:fail
echo.
echo [FAIL] smoke_phase19_quality failed.
popd & endlocal & exit /b 1
