import io
import os
import json
from flask import Flask, request, render_template_string, jsonify
from google import genai
from google.genai import types
from PIL import Image, ImageOps

app = Flask(__name__)
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AI Workshop Reception</title>
  <style>
    body { font-family: Arial, sans-serif; background: #f4f6f9; margin: 0; padding: 16px; color: #222; }
    .container { max-width: 500px; margin: auto; background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.08); }
    h2 { margin-top: 0; color: #1a237e; text-align: center; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: 14px; margin-bottom: 14px; background: #fafafa; }
    label { font-weight: bold; display: block; margin-bottom: 6px; }
    input[type="file"] { width: 100%; }
    button { width: 100%; padding: 14px; background: #1a237e; color: white; border: none; border-radius: 8px; font-size: 16px; font-weight: bold; cursor: pointer; }
    button:disabled { background: #9fa8da; }
    .result { margin-top: 20px; padding: 15px; border-radius: 8px; background: #e8f5e9; border: 1px solid #a5d6a7; display: none; }
    .match-ok { color: #2e7d32; font-weight: bold; }
    .match-warn { color: #c62828; font-weight: bold; }
    pre { white-space: pre-wrap; font-size: 13px; background: #fff; padding: 10px; border-radius: 6px; border: 1px solid #ccc; }
  </style>
</head>
<body>
  <div class="container">
    <h2>🚗 AI Vehicle Check-In</h2>
    <form id="scanForm">
      <div class="card">
        <label>1. Scan Mulkiya (Registration Card)</label>
        <input type="file" id="mulkiya" accept="image/*" capture="environment" required>
      </div>
      <div class="card">
        <label>2. Scan Car Exterior (Plate & Body)</label>
        <input type="file" id="car" accept="image/*" capture="environment" required>
      </div>
      <div class="card">
        <label>3. Scan Odometer (Dashboard KM)</label>
        <input type="file" id="odometer" accept="image/*" capture="environment" required>
      </div>
      <button type="submit" id="submitBtn">Analyze & Generate Job Card</button>
    </form>

    <div id="resultBox" class="result">
      <h3>📋 Draft Job Card Ready</h3>
      <p id="plateStatus"></p>
      <pre id="jsonOutput"></pre>
    </div>
  </div>

  <script>
    function resizeImage(file, maxDim = 1024, quality = 0.8) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = (e) => {
          const img = new Image();
          img.onload = () => {
            let w = img.width;
            let h = img.height;
            if (w > maxDim || h > maxDim) {
              if (w > h) {
                h = Math.round((h * maxDim) / w);
                w = maxDim;
              } else {
                w = Math.round((w * maxDim) / h);
                h = maxDim;
              }
            }
            const canvas = document.createElement('canvas');
            canvas.width = w;
            canvas.height = h;
            canvas.getContext('2d').drawImage(img, 0, 0, w, h);
            canvas.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
          };
          img.onerror = reject;
          img.src = e.target.result;
        };
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }

    document.getElementById('scanForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = document.getElementById('submitBtn');
      btn.disabled = true;
      btn.innerText = "Optimizing & Scanning with AI...";

      try {
        const [mulkiyaBlob, carBlob, odoBlob] = await Promise.all([
          resizeImage(document.getElementById('mulkiya').files[0]),
          resizeImage(document.getElementById('car').files[0]),
          resizeImage(document.getElementById('odometer').files[0])
        ]);

        const formData = new FormData();
        formData.append('mulkiya', mulkiyaBlob, 'mulkiya.jpg');
        formData.append('car', carBlob, 'car.jpg');
        formData.append('odometer', odoBlob, 'odometer.jpg');

        const res = await fetch('/analyze', { method: 'POST', body: formData });
        const data = await res.json();

        if (!res.ok || data.error) {
          throw new Error(data.error || "Server error (" + res.status + ")");
        }

        document.getElementById('resultBox').style.display = 'block';
        const statusEl = document.getElementById('plateStatus');
        if (data.plate_match) {
          statusEl.innerHTML = "✅ Plate Number Matched: " + data.mulkiya_plate;
          statusEl.className = "match-ok";
        } else {
          statusEl.innerHTML = "⚠️ Plate Mismatch! Mulkiya: " + data.mulkiya_plate + " vs Car: " + data.car_plate;
          statusEl.className = "match-warn";
        }
        document.getElementById('jsonOutput').innerText = JSON.stringify(data, null, 2);
      } catch (err) {
        alert("Error scanning images: " + err.message);
      } finally {
        btn.disabled = false;
        btn.innerText = "Analyze & Generate Job Card";
      }
    });
  </script>
</body>
</html>
"""

def prepare_image(file_storage, max_size=(1024, 1024)):
    img = Image.open(file_storage)
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail(max_size)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    img.close()
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")

@app.route("/")
def index():
    return render_template_string(HTML_PAGE)

@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        mulkiya_part = prepare_image(request.files["mulkiya"])
        car_part = prepare_image(request.files["car"])
        odo_part = prepare_image(request.files["odometer"])

        prompt = """
        You are a UAE automotive workshop check-in AI. Analyze these 3 images in order:
        Image 1: UAE Mulkiya (vehicle registration card).
        Image 2: Exterior photo of the car showing license plate and body condition.
        Image 3: Dashboard odometer cluster.

        Extract all details into strict JSON with these exact keys:
        - mulkiya_plate: string (plate number & emirate code from Mulkiya)
        - car_plate: string (plate number & code read from car exterior)
        - plate_match: boolean (true if both plates match, ignoring spaces)
        - vin_chassis: string (17-character VIN from Mulkiya)
        - owner_name: string (owner name in English)
        - car_make_model: string (make, model, year, and color)
        - expiry_date: string (registration expiry date)
        - odometer_km: string (mileage reading from dashboard)
        - warning_lights: list of strings (any active dashboard warning lights)
        - exterior_condition: string (note any visible scratches, dents, or 'Clean')
        Return ONLY raw JSON, no markdown formatting.
        """

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, mulkiya_part, car_part, odo_part]
        )

        clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        return jsonify(json.loads(clean_text))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
