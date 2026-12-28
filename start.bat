@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="--help" goto help
if /i "%~1"=="/?" goto help
if not "%~1"=="" goto invalid
if not "%BUFS_PORTAL_DEMO%"=="1" call :portal
if defined BUFS_PUBLIC_ORIGIN (
    uv run python -m app.main
) else (
    uv run python -m app.main --open --no-scope-check
)
exit /b %errorlevel%

:portal
where docker.exe >nul 2>&1 || goto unavailable
docker info --format "{{.OSType}}" 2>nul | findstr /i /x "linux" >nul || goto unavailable
echo Preparing the private BUFS browser...
docker build --quiet --tag bufs-portal:12 --file infrastructure\docker\student_portal\Dockerfile app
if errorlevel 1 goto unavailable
docker build --quiet --tag bufs-browser:1 --file infrastructure\docker\browser\Dockerfile app
if errorlevel 1 goto unavailable
docker build --quiet --tag bufs-eclass:3 --file infrastructure\docker\eclass\Dockerfile app
if errorlevel 1 goto unavailable
docker build --quiet --tag bufs-library:3 --file infrastructure\docker\library\Dockerfile app
if errorlevel 1 goto unavailable
exit /b 0

:unavailable
echo Private sign-in needs the Docker Linux engine and the BUFS browser image.
echo Start Docker and run start.bat again to retry. Public search is still available.
exit /b 0

:invalid
echo Use start.bat to run the web app.
exit /b 2

:help
echo BUFS Student Assistant - web application
echo Run start.bat to build the private browser and open the website.
echo Sign-in runs in a temporary Docker container on the server.
echo For web hosting, set BUFS_PUBLIC_ORIGIN to your HTTPS origin and PORT to the server port.
exit /b 0
