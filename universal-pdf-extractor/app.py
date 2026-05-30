from flask import Flask, render_template, request, jsonify, send_file
from datetime import datetime
from config import DAILY_LIMIT, ip_usage
from extractor import extract_text_from_pdf
from ai_client import call_ai
from excel_builder import build_excel

app = Flask(__name__)

# ── IP helpers ─────────────────────────────────────────────────────────────────
def get_ip():
    return request.headers.get('X-Forwarded-For', request.remote_addr).split(',')[0].strip()

def get_ip_usage(ip):
    today = datetime.now().strftime('%Y-%m-%d')
    if ip_usage[ip]["date"] != today:
        ip_usage[ip] = {"count": 0, "date": today}
    return ip_usage[ip]

def increment_ip(ip):
    get_ip_usage(ip)
    ip_usage[ip]["count"] += 1
    return DAILY_LIMIT - ip_usage[ip]["count"]

# ── Routes ─────────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/status')
def status():
    ip = get_ip(); u = get_ip_usage(ip)
    return jsonify({'remaining': DAILY_LIMIT - u['count'], 'used': u['count']})

@app.route('/extract', methods=['POST'])
def extract():
    ip = get_ip(); u = get_ip_usage(ip)
    if u['count'] >= DAILY_LIMIT:
        return jsonify({'limit_exhausted': True, 'remaining': 0})

    pdf_file = request.files.get('pdf')
    if not pdf_file:
        return jsonify({'error': 'No file'})

    try:
        extracted = extract_text_from_pdf(pdf_file)
        if isinstance(extracted, dict):
            text = extracted.get("full_text", "")
        else:
            text = extracted 
    except Exception as e:
        return jsonify({'error': str(e)})

    if not text.strip():
        return jsonify({'error': 'No text found in PDF'})

    try:
        data = call_ai(text)
        remaining = increment_ip(ip)
    except Exception as e:
        err = str(e)
        print("EXTRACT ERROR:", err)
        if '429' in err and 'TPD' in err:
            return jsonify({'error': 'daily_limit', 'wait_time': 'tomorrow'})
        elif '429' in err:
            return jsonify({'error': 'rate_limit', 'wait_time': '1 minute'})
        elif 'Expecting value' in err:
            return jsonify({'error': 'rate_limit', 'wait_time': '2 minutes'})
        return jsonify({'error': f'AI extraction failed: {err}'})
    vendor = data.get('vendor_name', 'Unknown') or 'Unknown'
    rows = data.get('line_items', [])
    for r in rows:
        if isinstance(r, dict):
            r['source_file'] = pdf_file.filename

    return jsonify({'rows': rows, 'vendor_name': vendor, 'remaining': remaining})

@app.route('/download', methods=['POST'])
def download():
    all_data = request.json.get('data', {})
    buf = build_excel(all_data)
    return send_file(buf,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='invoices_extracted.xlsx')

if __name__ == '__main__':
    print("\n🚀 InvoiceAI running → http://localhost:5000\n")
    app.run(debug=True, port=5000)