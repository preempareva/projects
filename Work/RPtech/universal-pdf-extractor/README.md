# Universal PDF Extractor (InvoiceAI)

Extract invoice line-items from PDFs via a small Flask web app + Groq LLM.

## Quickstart (Windows)

1. Create venv + install deps:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   ```

2. Configure the Groq key:

   - Copy `.env.example` to `.env`
   - Set `GROQ_API_KEY` inside `.env`

3. Run the app:

   ```powershell
   .\.venv\Scripts\python app.py
   ```

4. Open `http://localhost:5000`

## Notes

- `.env` is ignored by git; keep secrets out of the repo.
- The `/extract` endpoint enforces a per-IP daily limit via `config.py`.
