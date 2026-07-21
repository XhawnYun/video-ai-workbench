@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py assets index --media-type video --limit 10
if errorlevel 1 goto fail

call :run python run.py assets debug-match --query "short drama dialogue conflict" --media-type video --asset-domain short_drama --top-k 10
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o semantic_commentary --mode short_drama_commentary --asset-domain short_drama 2>&1
if errorlevel 1 (
    echo [WARN] Using test_video_report.json fallback
    call :run python run.py rewrite -a outputs\reports\test_video_report.json -o semantic_commentary --mode short_drama_commentary --asset-domain short_drama
    if errorlevel 1 goto fail
)

call :run python run.py storyboard inspect -s outputs\storyboards\semantic_commentary.json
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\semantic_commentary.json -o outputs\videos --preview --use-assets --asset-domain short_drama --subtitle-policy cover_source --audio-policy duck_assets --bgm-volume 0.08
if errorlevel 1 goto fail

call :run python run.py video probe -i outputs\videos\semantic_commentary_preview.mp4
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase18_semantic_assets completed.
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
echo [FAIL] smoke_phase18_semantic_assets failed.
popd
endlocal
exit /b 1
