@echo off
rem Lance Fajma en local : serveur Django (port 8000) + interface (port 8080), puis ouvre le navigateur.
rem Double-cliquez sur ce fichier. Fermez les deux fenetres noires pour tout arreter.
rem
rem L'adresse du reseau change a chaque lieu (maison, bureau, hotel). Elle est donc retrouvee a chaque
rem lancement et autorisee cote Django, pour que le telephone puisse ouvrir Fajma sur le meme Wi-Fi.
rem Le serveur Django reste attache a 127.0.0.1 : seule l'interface est visible sur le reseau local.
cd /d "%~dp0"

set LAN_IP=
rem Adaptateur qui a une passerelle par defaut : la vraie carte reseau, pas une carte virtuelle.
rem Ecrit sans tube ^| : dans un for /f, il ne survit pas au passage a PowerShell.
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "$a=@(Get-NetIPConfiguration).Where({$null -ne $_.IPv4DefaultGateway}); if ($a.Count -gt 0) { $a[0].IPv4Address.IPAddress }"`) do set LAN_IP=%%i

if defined LAN_IP (
  set DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,%LAN_IP%
  set DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080,http://%LAN_IP%:8080
) else (
  set DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
  set DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080
)

netstat -ano | findstr ":8000 " | findstr LISTENING >nul
if errorlevel 1 (
  start "Fajma - serveur" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000"
)

netstat -ano | findstr ":8080 " | findstr LISTENING >nul
if errorlevel 1 (
  start "Fajma - interface" cmd /k "cd /d "%~dp0" && npx vite dev --port 8080"
)

timeout /t 8 /nobreak >nul
start "" http://localhost:8080/auth

echo.
echo   Fajma est lance.
echo.
echo   Sur cet ordinateur : http://localhost:8080
if defined LAN_IP echo   Sur votre telephone  : http://%LAN_IP%:8080   (meme Wi-Fi que cet ordinateur)
if not defined LAN_IP echo   Telephone : aucun reseau detecte (Wi-Fi coupe ?). Rebranchez puis relancez ce fichier.
echo.
echo   Pour tout arreter : fermez les deux fenetres "Fajma - serveur" et "Fajma - interface".
echo.
timeout /t 20
