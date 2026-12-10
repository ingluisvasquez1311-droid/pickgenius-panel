name: Actualizar Marcadores (ESPN + LiveScore)

on:
  schedule:
    # Ejecuta cada 30 minutos automáticamente
    - cron: '*/30 * * * *'
  # Permite disparar el botón "🚀 Run Workflow (GitHub)" desde @SaluNet_bot
  workflow_dispatch:

permissions:
  contents: write

jobs:
  update-scores:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repositorio
        uses: actions/checkout@v4

      - name: Configurar Python 3.11
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Ejecutar extractor dual ESPN + LiveScore
        run: python actualizar_marcadores.py

      - name: Publicar marcadores.json en GitHub Pages
        run: |
          git config user.name "PickGenius Bot"
          git config user.email "actions@github.com"
          git add marcadores.json
          if ! git diff --cached --quiet; then
            git commit -m "chore: actualizar marcadores.json (ESPN + LiveScore)"
            git push
          else
            echo "Sin cambios nuevos en marcadores.json"
          fi
