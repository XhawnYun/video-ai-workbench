@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py health
if errorlevel 1 goto fail

call :run python run.py --help
if errorlevel 1 goto fail

call :run python run.py init
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py analyze -i outputs\test_video.mp4 -o outputs\reports --fast
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\test_video_report.json -o smoke_storyboard --no-assets
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\smoke_storyboard.json -o outputs\videos --dry-run
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\smoke_storyboard.json -o outputs\videos --preview
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase0 completed.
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
echo [FAIL] smoke_phase0 failed.
popd
endlocal
exit /b 1
