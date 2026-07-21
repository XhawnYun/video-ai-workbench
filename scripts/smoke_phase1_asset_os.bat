@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py assets manifest
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py assets lint --asset-domain short_drama
if errorlevel 1 goto fail

call :run python run.py assets classify --dir assets\local
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\test_video_report.json -o assetos_test --nick "short_drama" --asset-domain short_drama
if errorlevel 1 goto fail

call :run python run.py storyboard inspect -s outputs\storyboards\assetos_test.json
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\assetos_test.json -o outputs\videos --preview --use-assets --asset-domain short_drama --audio-policy duck_assets --bgm-volume 0.10
if errorlevel 1 goto fail

call :run python run.py video probe -i outputs\videos\assetos_test_preview.mp4
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase1_asset_os completed.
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
echo [FAIL] smoke_phase1_asset_os failed.
popd
endlocal
exit /b 1
