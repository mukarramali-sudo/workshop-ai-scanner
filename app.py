import io
import os
import json
from flask import Flask, request, send_file, jsonify
from google import genai
from google.genai import types
from PIL import Image, ImageOps

app = Flask(__name__)
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

def prepare_image(file_storage, max_size=(850, 850)):
    img = Image.open(file_storage)
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail(max_size)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    img.close()
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")

@app.route("/")
def index():
    return send_file("index.html")

@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        contents = []
        image_labels = []

        ordered_keys = [
            ("mulkiya", "UAE Mulkiya (vehicle registration card)"),
            ("front", "Front exterior photo of the car showing license plate and bumper"),
            ("odometer", "Dashboard odometer and fuel gauge cluster"),
            ("back", "Rear exterior photo of the car"),
            ("left", "Left side exterior photo of the car"),
            ("right", "Right side exterior photo of the car"),
        ]

        for key, desc in ordered_keys:
            if key in request.files and request.files[key].filename:
                contents.append(prepare_image(request.files[key]))
                image_labels.append(f"Image {len(contents)}: {desc}")

        prompt = (
            "You are a UAE automotive workshop check-in AI. Analyze these "
            + str(len(contents))
            + " images:\n"
            + "\n".join(image_labels)
            + "\n\nExtract all details into strict JSON with these exact keys:\n"
            '- emirate: string (e.g., "ABU DHABI", "DUBAI", "SHARJAH")\n'
            '- plate_code: string (plate category/code, e.g., "2", "22", "A")\n'
            '- plate_number: string (numeric plate number, e.g., "58659")\n'
            "- mulkiya_plate: string (full plate from Mulkiya)\n"
            "- car_plate: string (full plate read from car exterior)\n"
            "- plate_match: boolean (true if Mulkiya plate matches exterior plate, ignoring spaces/slashes)\n"
            "- vin_chassis: string (17-character VIN from Mulkiya)\n"
            "- owner_name: string (owner name in English)\n"
            '- car_make_model: string (make, model, year, and color, e.g., "BYD Tang · 2026")\n'
            '- engine_type: string (e.g., "Petrol", "Diesel", "Hybrid", "Plug-In Hybrid Electric Vehicle", "Electric")\n'
            "- expiry_date: string (registration expiry date)\n"
            '- odometer_km: string (formatted mileage reading with commas, e.g., "21,005")\n'
            '- fuel_level: string (estimated fuel gauge reading if visible, e.g., "40-60%", "Full", "1/2", or "N/A")\n'
            "- warning_lights: list of strings (any active dashboard warning lights)\n"
            '- exterior_condition: string (note any visible scratches, dents across all exterior angles, or "Clean")\n'
            "Return ONLY raw JSON, no markdown formatting."
        )

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt] + contents
        )

        clean_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        return jsonify(json.loads(clean_text))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
