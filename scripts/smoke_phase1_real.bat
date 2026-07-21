@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py health
if errorlevel 1 goto fail

call :run python run.py assets scan
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py analyze -i data\downloads\real_test.mp4 -o outputs\reports
if errorlevel 1 goto :warn_no_video

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o real_storyboard_llm --nick "短剧解说" --no-assets
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\real_storyboard_llm.json -o outputs\videos --preview
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o real_storyboard_assets --nick "短剧解说"
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\real_storyboard_assets.json -o outputs\videos --preview --use-assets
if errorlevel 1 goto fail

goto :ok

:warn_no_video
echo [WARN] No real_test.mp4 found at data\downloads\real_test.mp4
echo        Place a real short drama video there and re-run.
echo        Using outputs\test_video.mp4 as fallback...
call :run python run.py analyze -i outputs\test_video.mp4 -o outputs\reports --fast
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\test_video_report.json -o real_storyboard_llm --nick "短剧解说" --no-assets
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\real_storyboard_llm.json -o outputs\videos --preview
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\test_video_report.json -o real_storyboard_assets --nick "短剧解说"
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\real_storyboard_assets.json -o outputs\videos --preview --use-assets
if errorlevel 1 goto fail

:ok
echo.
echo [OK] smoke_phase1 completed.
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
echo [FAIL] smoke_phase1 failed.
popd
endlocal
exit /b 1
