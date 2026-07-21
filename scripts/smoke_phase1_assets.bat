@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py assets prune
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py assets debug-match --query "short drama" --media-type video --top-k 10
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o real_storyboard_assets_v3 --nick "short_drama"
if errorlevel 1 (
    echo [WARN] rewrite with real_test_report.json failed, using test_video_report.json
    call :run python run.py rewrite -a outputs\reports\test_video_report.json -o real_storyboard_assets_v3 --nick "short_drama"
    if errorlevel 1 goto fail
)

echo.
echo Checking asset paths in storyboard JSON...
findstr /N /I "asset_path asset_media_type test_ .jpg .mp4" outputs\storyboards\real_storyboard_assets_v3.json
echo.

call :run python run.py edit -s outputs\storyboards\real_storyboard_assets_v3.json -o outputs\videos --preview --use-assets
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase1_assets completed.
popd
endlocal
exit /b 0

:run
echo.
echo [RUN] %*
%*
exit /b %ERRORLEVEL%

:fail
echo.
echo [FAIL] smoke_phase1_assets failed.
popd
endlocal
exit /b 1
