# 한글 도우미 배포 파일 만들기
# 실행: 이 폴더에서  powershell -ExecutionPolicy Bypass -File build.ps1
# 결과: release\HangulDoumi_v버전.zip  (GitHub Releases 에 올릴 파일. GitHub 은 첨부 파일 이름의 한글을 지워서 영어 이름으로 만듦)
param([string]$Version = "1.0.0")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "1) 테스트 실행"
python -m unittest discover -s tests -t .
if ($LASTEXITCODE -ne 0) { throw "테스트 실패 - 배포 파일을 만들지 않음" }

Write-Host "2) .exe 만들기 (PyInstaller)"
python -m PyInstaller --noconfirm --distpath dist --workpath build "한글도우미.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 실패" }

Write-Host "3) data, templates 폴더를 .exe 옆에 복사"
$out = "dist\한글도우미"
New-Item -ItemType Directory -Force "$out\data", "$out\templates" | Out-Null
Copy-Item "data\*.json" "$out\data\" -Force
Copy-Item "templates\*.hwpx" "$out\templates\" -Force
Copy-Item "README.md" "$out\사용 안내.md" -Force

Write-Host "4) 키가 섞여 들어가지 않았는지 검사"
# 이 PC의 설정 파일(키가 암호화돼 있음)은 %APPDATA% 에만 있고 배포 폴더에는 없어야 함
$bad = Get-ChildItem $out -Recurse -File -Include *.json, *.md, *.txt |
    Select-String -Pattern 'dpapi:', 'gsk_[A-Za-z0-9]{20}', 'AIza[0-9A-Za-z_\-]{30}', 'AQ\.[0-9A-Za-z_\-]{30}', 'sk-[A-Za-z0-9_\-]{30}' -List
if ($bad) { $bad | ForEach-Object { Write-Host "  키처럼 보이는 글자: $($_.Path)" }; throw "배포 폴더에 키가 있음 - 배포 파일을 만들지 않음" }
if (Get-ChildItem $out -Recurse -Filter settings.json) { throw "배포 폴더에 settings.json 이 있음 - 만들지 않음" }

Write-Host "5) 압축"
New-Item -ItemType Directory -Force "release" | Out-Null
$zip = "release\HangulDoumi_v$Version.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $out -DestinationPath $zip
Write-Host "완료: $zip"
