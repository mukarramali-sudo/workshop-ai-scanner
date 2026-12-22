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
  <title>AI Workshop Check-In</title>
  <style>
    * { box-sizing: border-box; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      background: #f5f7f8;
      margin: 0;
      padding: 16px;
      color: #1f2937;
    }
    .page { max-width: 860px; margin: auto; }

    /* Capture Form Card */
    .capture-box {
      background: #ffffff;
      border-radius: 16px;
      padding: 20px;
      border: 1px solid #e5e7eb;
      box-shadow: 0 2px 10px rgba(0,0,0,0.04);
      margin-bottom: 20px;
    }
    .capture-title {
      font-size: 18px;
      font-weight: 700;
      margin: 0 0 14px 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .upload-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
      gap: 10px;
      margin-bottom: 16px;
    }
    .upload-tile {
      position: relative;
      border: 1.5px dashed #cbd5e1;
      border-radius: 12px;
      background: #f8fafc;
      height: 110px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      cursor: pointer;
      overflow: hidden;
      transition: border-color 0.2s, background 0.2s;
    }
    .upload-tile:hover { border-color: #16a34a; background: #f0fdf4; }
    .upload-tile.has-file { border-style: solid; border-color: #16a34a; }
    .upload-tile input[type="file"] {
      position: absolute;
      inset: 0;
      opacity: 0;
      cursor: pointer;
      width: 100%;
      height: 100%;
    }
    .upload-tile img.thumb {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: none;
    }
    .upload-tile .tile-label {
      position: relative;
      z-index: 2;
      font-size: 12px;
      font-weight: 600;
      color: #334155;
      background: rgba(255,255,255,0.88);
      padding: 4px 8px;
      border-radius: 6px;
    }
    .btn-primary {
      width: 100%;
      padding: 14px;
      background: #16a34a;
      color: #fff;
      border: none;
      border-radius: 10px;
      font-size: 15px;
      font-weight: 700;
      cursor: pointer;
    }
    .btn-primary:disabled { background: #86efac; cursor: not-allowed; }

    /* Dashboard Result View */
    #dashboard { display: none; }

    /* Top Header */
    .top-header {
      display: flex;
      align-items: center;
      gap: 14px;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }
    .mulkiya-thumb {
      width: 68px;
      height: 52px;
      border-radius: 10px;
      object-fit: cover;
      border: 1px solid #d1d5db;
      background: #fef3c7;
      flex-shrink: 0;
    }
    .owner-block { flex: 1; min-width: 220px; }
    .owner-name {
      font-size: 20px;
      font-weight: 700;
      color: #111827;
      margin: 0 0 6px 0;
      line-height: 1.2;
    }
    .vehicle-meta {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      font-size: 14px;
      color: #4b5563;
    }
    .plate-badge {
      display: inline-flex;
      align-items: center;
      border: 1.5px solid #1f2937;
      border-radius: 6px;
      background: #ffffff;
      font-weight: 700;
      font-size: 13px;
      color: #111827;
      overflow: hidden;
    }
    .plate-badge span {
      padding: 3px 8px;
      border-right: 1px solid #e5e7eb;
    }
    .plate-badge span:last-child { border-right: none; }
    .plate-emirate { font-size: 10px; letter-spacing: 0.4px; color: #374151; text-transform: uppercase; }
    .sub-status {
      font-size: 12px;
      color: #6b7280;
      margin-top: 6px;
    }

    /* Green Ready Banner */
    .ready-banner {
      background: #e3f5e8;
      border-radius: 12px;
      padding: 14px 18px;
      display: flex;
      align-items: center;
      gap: 14px;
      margin-bottom: 14px;
    }
    .ready-icon {
      width: 34px;
      height: 34px;
      border-radius: 50%;
      background: #16a34a;
      color: #fff;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: bold;
      font-size: 16px;
      flex-shrink: 0;
    }
    .ready-banner.warn { background: #fee2e2; }
    .ready-banner.warn .ready-icon { background: #dc2626; }
    .ready-title { font-weight: 700; font-size: 15px; color: #14532d; margin: 0; }
    .ready-banner.warn .ready-title { color: #7f1d1d; }
    .ready-sub { font-size: 12px; color: #166534; margin: 2px 0 0 0; }

    /* 4-Step Timeline Card */
    .timeline-card {
      background: #ffffff;
      border: 1px solid #e5e7eb;
      border-radius: 14px;
      padding: 18px 20px;
      margin-bottom: 20px;
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 12px;
    }
    .step { position: relative; }
    .step-top {
      display: flex;
      align-items: center;
      margin-bottom: 8px;
    }
    .step-circle {
      width: 34px;
      height: 34px;
      border-radius: 50%;
      background: #16a34a;
      color: #fff;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 15px;
      position: relative;
      z-index: 2;
      flex-shrink: 0;
    }
    .step-line {
      height: 2px;
      background: #22c55e;
      flex: 1;
      margin-left: 6px;
    }
    .step:last-child .step-line { display: none; }
    .step-name { font-weight: 700; font-size: 13px; color: #111827; }
    .step-time { font-weight: 400; color: #6b7280; font-size: 12px; margin-left: 4px; }
    .step-desc { font-size: 12px; color: #6b7280; margin-top: 2px; }

    /* Photos Bento Grid */
    .section-heading {
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.8px;
      color: #6b7280;
      text-transform: uppercase;
      margin: 0 0 10px 2px;
    }
    .bento-grid {
      display: grid;
      grid-template-columns: 1.15fr 1fr;
      gap: 10px;
      margin-bottom: 14px;
    }
    .bento-subgrid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }
    .photo-card {
      position: relative;
      border-radius: 14px;
      overflow: hidden;
      background: #e5e7eb;
      min-height: 135px;
    }
    .bento-hero { min-height: 280px; }
    .photo-card img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }
    .photo-tag {
      position: absolute;
      left: 10px;
      bottom: 10px;
      background: rgba(17, 24, 39, 0.72);
      color: #ffffff;
      font-size: 12px;
      font-weight: 600;
      padding: 3px 9px;
      border-radius: 6px;
      backdrop-filter: blur(4px);
    }

    /* Bottom Pills */
    .pills-row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 16px;
    }
    .spec-pill {
      background: #ffffff;
      border: 1px solid #e5e7eb;
      border-radius: 10px;
      padding: 8px 14px;
      font-size: 13px;
      color: #374151;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .spec-pill strong { color: #111827; font-weight: 700; }
    .spec-pill span.muted { color: #6b7280; }

    /* Details & Action Bar */
    .details-card {
      background: #ffffff;
      border: 1px solid #e5e7eb;
      border-radius: 14px;
      padding: 16px 18px;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 12px;
      margin-bottom: 14px;
    }
    .detail-item label {
      display: block;
      font-size: 11px;
      text-transform: uppercase;
      color: #6b7280;
      font-weight: 700;
      margin-bottom: 3px;
    }
    .detail-item div { font-size: 14px; font-weight: 600; color: #111827; }

    .actions-row {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }
    .btn-secondary {
      flex: 1;
      min-width: 160px;
      padding: 12px;
      border-radius: 10px;
      border: 1px solid #d1d5db;
      background: #ffffff;
      font-weight: 700;
      font-size: 14px;
      color: #111827;
      cursor: pointer;
    }
    .btn-whatsapp {
      flex: 1;
      min-width: 160px;
      padding: 12px;
      border-radius: 10px;
      border: none;
      background: #16a34a;
      font-weight: 700;
      font-size: 14px;
      color: #ffffff;
      cursor: pointer;
    }

    @media (max-width: 640px) {
      .timeline-card { grid-template-columns: 1fr 1fr; }
      .step-line { display: none; }
      .bento-grid { grid-template-columns: 1fr; }
      .bento-hero { min-height: 210px; }
    }
  </style>
</head>
<body>
  <div class="page">
    <!-- Upload / Capture Section -->
    <div class="capture-box" id="captureBox">
      <div class="capture-title">
        <span>🚗 New Vehicle Check-In</span>
        <span style="font-size:12px; color:#6b7280; font-weight:500;">Tap tiles to snap photos</span>
      </div>
      <form id="scanForm">
        <div class="upload-grid">
          <label class="upload-tile" id="tile-mulkiya">
            <img class="thumb" id="prev-mulkiya">
            <span class="tile-label">🪪 1. Mulkiya *</span>
            <input type="file" id="mulkiya" accept="image/*" capture="environment" required onchange="previewFile(this, 'mulkiya')">
          </label>
          <label class="upload-tile" id="tile-front">
            <img class="thumb" id="prev-front">
            <span class="tile-label">🚘 2. Front & Plate *</span>
            <input type="file" id="front" accept="image/*" capture="environment" required onchange="previewFile(this, 'front')">
