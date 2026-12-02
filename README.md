# 🔍 Digital Image Authenticity

**Can we really trust what we see?**

A personal project exploring digital image forensics, image manipulation detection, and evidence generation.

Ever looked at an image and wondered whether it's actually real? That's the question behind this project!

I built this project to explore how Python, digital forensics, and AI-related techniques can help us investigate images, identify suspicious patterns, and document our findings.

It's also been a fun way for me to learn more about cybersecurity, image processing, and the fascinating world of digital forensics. 🕵️‍♀️

---

## 💡 What does this project do?

The system analyzes digital images using different forensic techniques and generates structured results to help assess their integrity.

Here's what I've implemented so far:

### 🖼️ 1. Image Metadata Analysis
- Extracts image dimensions, file size, and other properties.
- Retrieves available EXIF metadata.
- Generates SHA-256 hashes for image identification and integrity verification.
- Examines JPEG quantization tables.
- Assigns unique analysis IDs.

### 🔬 2. Digital Forensic Analysis

A little detective work behind the scenes!

- **Noise Analysis:** Examines noise patterns in images.
- **Spatial Noise Analysis:** Studies noise variations across image regions.
- **Error Level Analysis (ELA):** Highlights differences that may indicate unusual editing or compression patterns.
- **Image Comparison:** Compares images to identify differences.
- **Automated Findings:** Generates human-readable observations from the analysis.

### 📁 3. Evidence Generation
- Saves image analysis results in JSON format.
- Stores forensic analysis results separately.
- Generates structured findings.
- Maintains image integrity information.

### 📄 4. PDF Evidence Report Generation

One of the major additions to the project!

Using a dedicated `report_generator.py` module, the system can generate PDF reports containing:

- Image metadata and identification details.
- Forensic analysis results.
- Findings and observations.
- Evidence integrity information.
- Report documentation.

The idea is to make the results easier to understand, share, and use as supporting documentation.

---

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| Python | Core programming |
| Pillow (PIL) | Image processing and metadata |
| NumPy | Numerical and noise analysis |
| JSON | Structured evidence storage |
| PDF generation | Forensic report creation |

---

## 📂 Project Structure

```text
digital-image-authenticity/
│
├── app.py
├── main.py
├── report_generator.py
├── requirements-evidence-report.txt
├── README.md
├── .gitignore
│
├── images/
│   └── Test images
│
└── reports/
    └── Generated PDF reports
```

---

## 🚀 Getting Started

Want to try it out? Here's how!

### 1. Clone the repository

```bash
git clone https://github.com/kavyaa-shuklaa/digital-image-authenticity.git
```

### 2. Enter the project folder

```bash
cd digital-image-authenticity
```

### 3. Create a virtual environment

```bash
python -m venv venv
```

### 4. Activate it (Windows)

```powershell
.\venv\Scripts\Activate.ps1
```

### 5. Install dependencies

```bash
pip install -r requirements-evidence-report.txt
```

### 6. Add images and run the application

Place your test images in the `images/` folder and run the appropriate project entry point.

Check the generated JSON files and PDF reports in the output folders.

---

## 🧪 A Note on Forensic Accuracy

An important thing I've learned while working on this project is that detecting an anomaly doesn't automatically mean detecting manipulation.

ELA, noise patterns, and metadata can provide useful clues, but none of them independently prove that an image is fake or authentic.

The system is designed to assist with preliminary analysis and evidence documentation, not replace expert forensic examination.

---

## 🗺️ What's Next?

This project is still evolving, and I have plenty of ideas for where to take it!

- [ ] Visual ELA maps and heatmaps.
- [ ] More advanced image manipulation detection.
- [ ] AI-generated image detection.
- [ ] Perceptual hashing.
- [ ] Testing with labelled original and manipulated image datasets.
- [ ] Improved interface and visualization.
- [ ] More comprehensive evidence verification.

---

## 👩‍💻 A Little About the Project

This is one of my personal projects, built out of curiosity about cybersecurity and the ways digital images can be manipulated.

What started as an exploration of image metadata gradually grew into a project involving forensic analysis, automated findings, and PDF evidence generation.

There's still a lot to learn and improve, but that's part of the fun!

---

⭐ If you find this project interesting, feel free to explore the repository!
