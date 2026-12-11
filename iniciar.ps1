# Inicia o Econom.IA na porta 8501, sem abrir um segundo servidor.
# Uso (na pasta do projeto):  .\iniciar.ps1
# Se o Windows bloquear o script:  powershell -ExecutionPolicy Bypass -File .\iniciar.ps1

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$python = Join-Path $PSScriptRoot "venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente virtual não encontrado em venv\. Crie o venv antes de iniciar." -ForegroundColor Red
    exit 1
}

# Já existe algo usando a porta 8501? Então não inicia outro servidor.
$ocupando = Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique
if ($ocupando) {
    Write-Host "Já existe um servidor na porta 8501. Nada foi iniciado." -ForegroundColor Yellow
    foreach ($id in $ocupando) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
        Write-Host ("  PID {0} - iniciado em {1}" -f $id, $proc.CreationDate)
        if ($proc) { Write-Host ("    {0}" -f $proc.CommandLine) -ForegroundColor DarkGray }
    }
    Write-Host ""
    Write-Host "Para reiniciar: aperte Ctrl+C no terminal onde o servidor está rodando e execute .\iniciar.ps1 de novo."
    Write-Host "Se não encontrar o terminal, encerre o servidor do Econom.IA pelo PID mostrado acima:"
    Write-Host "  taskkill /PID <pid> /T /F"
    exit 1
}

Write-Host "Iniciando o Econom.IA em http://localhost:8501 ..." -ForegroundColor Green
& $python -m streamlit run app.py
