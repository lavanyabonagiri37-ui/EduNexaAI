# 🎓 EduNexaAI – AP College Assistant

### AI-Powered Student Guidance Chatbot for Andhra Pradesh Colleges

EduNexaAI is a browser-based student assistance chatbot designed to help students explore college and course-related information in Andhra Pradesh.

The chatbot uses a structured college course dataset (CSV) to provide information about admissions, scholarships, internships, placements, and hostel fees.

It aims to make college information easier to access while avoiding unsupported or fabricated answers.

---

## 🌟 Key Features

- **College Information:** Explore available Andhra Pradesh college information.
- **Course Details:** Find courses and branches available in the supplied dataset.
- **Admissions:** Access available admission-related information.
- **Scholarships:** View scholarship details when provided in the dataset.
- **Internships:** Explore available internship information.
- **Placements:** Access placement information available in the dataset.
- **Hostel Fees:** View hostel fee details when available.
- **Dataset-Based Responses:** Answers are generated using the supplied CSV dataset.
- **Information Reliability:** The chatbot does not invent missing values.

## 📚 Five Major Information Domains

| Domain | Information |
|---|---|
| Admissions | Admission-related details |
| Scholarships | Scholarship information |
| Internships | Internship opportunities |
| Placements | Placement-related details |
| Hostel Fees | Hostel fee information |

## 🛠️ Technologies Used

- HTML5 – Webpage structure
- CSS3 – User interface and styling
- JavaScript – Chatbot functionality and data processing
- CSV – College and course dataset
- Visual Studio Code – Development environment
- Live Server / Python HTTP Server – Local hosting

## 📂 Project Structure

```text
CAMPUS-COMPASS-FIVE-DOMAINS-CONNECTED/
│
├── index.html
├── style.css
├── app.js
├── README.md
│
└── data/
    └── college_course_dataset.csv
```

## ⚙️ Installation and Execution

### Step 1: Clone the Repository

```bash
git clone https://github.com/lavanyabonagiri37-ui/student_chatbot.git
```

### Step 2: Open the Project

Open the extracted project folder in Visual Studio Code.

### Step 3: Start a Local Server

Using Python:

```bash
python -m http.server 8000
```

Alternatively, use the VS Code Live Server extension.

### Step 4: Open in Browser

Visit:

```text
http://localhost:8000
```

**Important:** Do not open `index.html` directly using `file://`. A local HTTP server is required for CSV fetching to work correctly.

## 📊 Dataset Information

The chatbot uses the supplied file:

`data/college_course_dataset.csv`

The dataset contains college and course-related information used by the chatbot.

The availability of information depends on the records present in the dataset.

## 🔒 Data Reliability and Limitations

- The chatbot reports information available in the supplied CSV dataset.
- Some fee, scholarship, placement, internship, hostel-fee and intake fields may be empty.
- Missing information is not fabricated.
- College information and verification notes should be checked against official college websites.
- The supplied dataset should be updated periodically to maintain accuracy.

## 🚀 Future Enhancements

- Integration with official college websites.
- Automatic updates of admission information.
- Expansion of the Andhra Pradesh college database.
- Improved natural language understanding.
- Student registration and login.
- Database integration.
- AI-powered conversational responses.

## 🎯 Project Objective

To develop an accessible and reliable student guidance platform that simplifies the process of exploring Andhra Pradesh colleges, courses and essential student-related information.

## 👩‍💻 Developer

**Project:** EduNexaAI – AP College Assistant

**GitHub Repository:**  
https://github.com/lavanyabonagiri37-ui/student_chatbot

---

*EduNexaAI – Making College Information Easier for Every Student.*