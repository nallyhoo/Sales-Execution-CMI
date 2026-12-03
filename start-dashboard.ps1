$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
}
finally {
    Pop-Location
}
