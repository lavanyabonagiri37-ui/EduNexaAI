# EduNexaAI — AP College Assistant

A separate browser-based chatbot powered by the supplied `college_course_dataset.csv`.

## Run locally
1. Extract this folder.
2. Open the folder in VS Code.
3. Install/use the Live Server extension, or run `python -m http.server 8000` from this folder.
4. Open `http://localhost:8000` in your browser.

Do not open `index.html` directly with `file://`; browsers commonly block `fetch()` from reading the local CSV that way.

## Files
- `index.html` — chatbot page
- `style.css` — interface styling
- `app.js` — CSV loading, searching and response logic
- `data/college_course_dataset.csv` — supplied dataset, copied without editing

## Data limitations
The chatbot reports only information present in the CSV. In particular, fee, scholarship, placement, internship, hostel-fee and some intake fields are empty in the supplied file. The chatbot does not invent those values. Course listings and verification notes should be checked against the linked official college sources.
