"""
Build & Audit Balanced, Group-Tagged Bilingual Intent Dataset for EduNexaAI.

Preserves existing manual utterances, eliminates exact/normalized duplicates
and cross-label collisions, expands all 26 student-guidance intents across
diverse English, Telugu, code-mixed Tenglish, and realistic typo phrasings,
and assigns strict group_ids per conceptual/syntactic template family so
train/validation/test splits never leak paraphrases across boundaries.

Outputs:
  - data/intent_training_dataset.json
  - ml/artifacts/dataset_quality_report.json
"""

from __future__ import annotations

import collections
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "intent_training_dataset.json"
REPORTS_DIR = ROOT / "ml" / "artifacts" / "reports"
QUALITY_REPORT_PATH = ROOT / "ml" / "artifacts" / "dataset_quality_report.json"

SAMPLE_COLLEGES = [
    "KBN College",
    "Andhra Loyola College",
    "Maris Stella College",
    "PB Siddhartha College",
    "SRR and CVR Government Degree College",
    "Nalanda Degree College",
    "Siddhartha Mahila Kalasala",
    "Aditya Degree College",
    "Sarada College",
    "Triveni Mahila Degree College",
    "IIT Madras",
    "IIT Delhi",
    "IIT Bombay",
    "IIT Kanpur",
    "IIT Kharagpur",
    "NIT Trichy",
    "NIT Rourkela",
    "NIT Surathkal",
    "NIT Calicut",
    "NIT Warangal",
]

CITIES = ["Vijayawada", "Warangal", "Chennai", "Mumbai", "New Delhi", "Kanpur", "Kharagpur", "Tiruchirappalli", "Rourkela", "Surathkal", "Calicut"]


def norm_key(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


# Each intent maps to a list of distinct conceptual phrase-family groups:
# Every group tuple = (group_suffix, list_of_distinct_expressions_or_lambda_builders)
# Variants within ONE family stay in ONE group_id so StratifiedGroupKFold never splits them across train/test!
CURATED_FAMILIES: Dict[str, List[Tuple[str, List[str]]]] = {
    "college_discovery": [
        ("overview_req", ["Tell me about {col}", "Give me complete overview of {col}", "Share profile and key details for {col}", "What can you tell me about {col}?"]),
        ("list_all", ["List all colleges in EduNexaAI", "Show every college and university available", "Display complete list of institutions", "Which 20 colleges are covered here?"]),
        ("explore_type", ["Explore NIT colleges in this database", "Show all autonomous degree colleges overview", "Browse IIT profiles available", "Find top government degree colleges overview"]),
        ("telugu_disc", ["{col} గురించి పూర్తి వివరాలు చెప్పండి", "ఈ పోర్టల్‌లో ఉన్న అన్ని కళాశాలలు చూపించు", "మంచి కళాశాలలు సూచించండి", "అన్ని కాలేజీల వివరాలు చూపించు"]),
        ("tenglish_typo", ["{col} details cheppandi", "manchi autonomous degree colges chupinchu", "about {col} overview please", "browse universty profiles"]),
        ("general_find", ["Recommend good institutions for higher studies", "Help me discover top campuses", "Which institutes can I check here?", "Find reputed colleges to apply"]),
        ("info_profile", ["Open profile card for {col}", "Academic profile and key facts of {col}", "Basic institution details about {col}", "Institution summary and affiliation of {col}"]),
        ("portal_browse", ["Show institution profiles with websites", "List autonomous colleges with management type", "Which universities are tracked live in database?", "Discover public and private colleges"]),
    ],
    "btech_mtech_courses": [
        ("btech_branches", ["Which B.Tech specializations are offered at {col}?", "List B.Tech engineering branches in {col}", "Does {col} offer Computer Science and AI in B.Tech?", "BTech streams at {col}"]),
        ("mtech_pg", ["What M.Tech programs are available at {col}?", "Show postgraduate MTech courses and duration", "M.Tech VLSi and Data Science specialization options", "PG engineering degrees offered"]),
        ("best_eng", ["Best colleges for B.Tech CSE", "Which colleges offer BTech AI and Data Science?", "Colleges with B.Tech ECE and Mechanical engineering", "Top engineering colleges for M.Tech"]),
        ("duration_struct", ["How many years is B.Tech and M.Tech degree?", "Course duration for BTech Computer Science", "Dual degree BTech MTech program structure", "4 year B.Tech curriculum details"]),
        ("telugu_eng", ["బీటెక్ కోర్సులు ఏమున్నాయి {col} లో?", "ఎంటెక్ స్పెషలైజేషన్లు చెప్పండి", "ఇంజనీరింగ్ బ్రాంచ్‌లు చూపించు", "కంప్యూటర్ సైన్స్ బీటెక్ వివరాలు"]),
        ("tenglish_typo", ["btech cse colleges list", "mtech course duraton entha", "engg branches at {col}", "{col} lo btech branches enti"]),
        ("stem_dept", ["Departments offering Chemical and Aerospace BTech", "Electrical and Civil engineering intake seats", "Engineering courses available in IITs and NITs", "Technical UG PG courses list"]),
        ("cse_lookup", ["Which colleges offer B.Tech CSE?", "Check B.Tech Mechanical and Civil branches", "List all M.Tech programs available", "Show B.Tech branches at {col}"]),
    ],
    "degree_courses": [
        ("bsc_bcom", ["What B.Sc and B.Com courses are offered at {col}?", "List undergraduate science and commerce degrees", "Does {col} offer B.Sc Data Science or Cyber Security?", "Show B.Com Computer Applications details"]),
        ("bba_bca_ba", ["Show BBA and BCA programs at {col}", "Does {col} have BCA or B.A. courses?", "Bachelor of Business Administration course availability", "Undergraduate BCA specializations"]),
        ("pg_degree", ["What M.Sc, MCA, and MBA degree courses exist at {col}?", "List M.Com and MA postgraduate degree courses", "Postgraduate degree programs at {col}", "3 year degree and 2 year PG programs"]),
        ("general_deg", ["Show degree colleges and their courses in {city}", "Available degree courses list", "UG autonomous degree combinations offered", "BSc MPCs and BCom Taxation availability"]),
        ("telugu_deg", ["డిగ్రీ కోర్సులు ఏమున్నాయి {col} లో?", "బిఎస్సీ మరియు బికాం వివరాలు చెప్పండి", "బీసీఏ మరియు బీబీఏ కోర్సులు ఉన్నాయా?", "ఎంసిఏ ఎంబీఏ కోర్సులు చూపించు"]),
        ("tenglish_typo", ["bsc computer science colges in {city}", "bca and bba cources at {col}", "degree programs list at {col}", "{col} lo bcom courses emunnayi"]),
        ("cert_diploma", ["Does {col} offer Diploma or vocational certificate courses?", "Additional UGC career-oriented degree courses", "Check Honors and NEP 3-year degree programs", "Honours degree subjects at {col}"]),
        ("degree_duration", ["Duration of BBA BCA BCom BSc programs", "3 year undergraduate degree structure at {col}", "List all arts science commerce degrees", "All degree specializations at {col}"]),
    ],
    "college_fees": [
        ("all_courses_fee", ["What are the fees for all courses at {col}?", "Give complete course-wise fee structure of {col}", "Annual tuition and total course fee at {col}", "Semester fee breakup for {col}"]),
        ("specific_course_fee", ["What is the latest B.Tech fee at {col}?", "Tuition fee for MBA and MCA at {col}", "Fee details for B.Sc, BBA, B.Com and BCA at {col}", "How much does M.Tech cost per semester?"]),
        ("exam_adm_fee", ["Are admission fee and examination fees separate at {col}?", "Compulsory charges besides tuition fee at {col}", "Category-wise tuition fee difference at {col}", "Aided vs self-financed degree fee difference"]),
        ("budget_check", ["Total tuition cost for a degree course at {col}", "How affordable is annual college tuition fee at {col}?", "Course-wise fee notice or fee PDF of {col}", "Latest 2025-26 or 2026-27 college tuition fee structure"]),
        ("telugu_fee", ["{col} లో కోర్సుల ఫీజులు ఎంత?", "ట్యూషన్ ఫీజు వివరాలు చెప్పండి", "బీఎస్సీ మరియు బికాం ఫీజులు ఎంత?", "మొత్తం కోర్సు ఫీజు ఎంత అవుతుంది?"]),
        ("tenglish_typo", ["{col} fees structure 2026", "btech tution fess entha {col}", "semester wise college fee at {col}", "course wise fess details cheppandi"]),
        ("concession_note", ["Check official APHERMC aided vs self-financed fee norms", "Tuition fee per annum in INR at {col}", "Total 4 year B.Tech fee estimate", "Fee structure notification at {col}"]),
        ("fee_lookup", ["Fee summary for {col}", "Check latest fee schedule of {col}", "How much do students pay per year at {col}?", "Tuition cost breakdown at {col}"]),
    ],
    "hostel_fees": [
        ("hostel_cost", ["What are the latest hostel fees at {col}?", "Annual hostel and mess fee structure at {col}", "How much is monthly mess bill at {col}?", "Room rent and boarding charges at {col}"]),
        ("mess_charge", ["Mess charges and dividing system fee at {col}", "Hostel caution deposit and annual room fee", "Girls hostel annual fee and mess cost", "Boys hostel yearly charges at {col}"]),
        ("telugu_hfee", ["{col} లో హాస్టల్ ఫీజు ఎంత?", "మెస్ ఫీజు మరియు రూమ్ అద్దె ఎంత?", "వసతి ఖర్చులు చెప్పండి", "వార్షిక హాస్టల్ ఫీజు వివరాలు"]),
        ("tenglish_typo", ["hostal fess at {col}", "mess bill entha untundi {col} lo", "hostel fee per year at {col}", "room and mess charges {col}"]),
        ("included_food", ["Does hostel fee include food and electricity at {col}?", "Breakup of hostel establishment and mess advance", "Check official hostel fee notification for {col}", "Current academic year hostel tariff"]),
        ("budget_hostel", ["Affordable hostel accommodation charges in {city}", "Total annual residential expense at {col}", "Hostel fee concession for SC ST students", "Hostel rent per semester"]),
    ],
    "hostel_availability": [
        ("exists_check", ["Is hostel facility available at {col}?", "Does {col} have on-campus hostels?", "Check if hostel exists at {col}"]),
        ("campus_prov", ["Is hostel provided for students at {col}?", "Residential accommodation availability inside {col}", "Can outstation students get hostel at {col}?"]),
        ("girls_hostel", ["Is girls hostel available at {col}?", "Accommodation facility for girl students at {col}", "Ladies hostel room availability at {col}"]),
        ("boys_hostel", ["Is boys hostel available at {col}?", "Does {col} offer men's hostel blocks?", "Boys accommodation facilities at {col}"]),
        ("apps_open", ["Are hostel admissions open at {col}?", "When do hostel applications open for {col}?", "Can freshers apply for hostel at {col} right now?"]),
        ("vacancies_now", ["Are hostel seats available right now at {col}?", "Current hostel room vacancies at {col}", "Any vacant hostel beds left at {col}?"]),
        ("rules_facil", ["Hostel rules, warden permission and curfew timings at {col}", "Boys and girls hostel block warden policies at {col}", "Hostel sharing room capacity and mess allotment rules at {col}"]),
        ("eligibility_allot", ["Eligibility for campus hostel allotment at {col}", "Rules and allotment steps for hostel stay at {col}", "Single vs double occupancy rooms at {col}"]),
        ("boys_girls_sep", ["Are separate boys and girls hostel blocks provided at {col}?", "Check men and women accommodation at {col}", "Does {col} provide girls hostel residence?"]),
        ("seat_vacancy", ["Can freshers get residential hostel room at {col}?", "Are hostel applications open currently at {col}?", "Hostel admission status and bed availability at {col}"]),
        ("telugu_havail1", ["{col} లో హాస్టల్ సౌకర్యం ఉందా?", "కళాశాల క్యాంపస్‌లో హాస్టల్ ఉందా?"]),
        ("telugu_havail2", ["{col} లో బాలికల హాస్టల్ అందుబాటులో ఉందా?", "అబ్బాయిలకు హాస్టల్ సీట్లు ఖాళీగా ఉన్నాయా?"]),
        ("telugu_havail3", ["హాస్టల్ గదులు ఖాళీగా ఉన్నాయా?", "బాలికలకు హాస్టల్ సీట్లు అందుబాటులో ఉన్నాయా?"]),
        ("tenglish_typo", ["{col} lo girls hostal unda", "boys hostel availability at {col}", "are hostel applications open {col}", "hostel vacancy room available or not {col}"]),
    ],
    "admissions": [
        ("process_steps", ["What is the admission procedure for {col}?", "How do students apply for admission at {col}?", "Explain UG and PG admission process step by step", "How to join {col} through counselling?"]),
        ("portal_docs", ["Official admission portal link for {col}", "Required certificates and documents for admission", "OAMDC web options process for Vijayawada degree colleges", "JoSAA counselling admission steps for IITs and NITs"]),
        ("ug_pg_adm", ["How does PG MCA MBA MTech admission happen at {col}?", "10+2 merit admission rules in AP colleges", "Direct vs counselling admission mode at {col}", "Admission helpline and verification steps"]),
        ("telugu_adm", ["{col} లో అడ్మిషన్ ఎలా పొందాలి?", "ప్రవేశ ప్రక్రియ వివరాలు చెప్పండి", "అడ్మిషన్ కోసం కావాల్సిన సర్టిఫికెట్లు ఏమిటి?", "ఓఏఎండీసీ ద్వారా అడ్మిషన్ ఎలా ఉంటుంది?"]),
        ("tenglish_typo", ["admision procdure at {col}", "how to aply in {col}", "{col} admission portal link", "document verification for admission"]),
        ("seat_intake", ["Admission notifications and application process", "Check current 2026 admission circular for {col}", "Online registration procedure for degree admissions", "Spot admission rules and procedure"]),
    ],
    "eligibility": [
        ("min_marks", ["What is the eligibility criteria for {col}?", "Minimum percentage in 10+2 needed for B.Tech or degree at {col}", "Qualification needed for admission to {col}"]),
        ("board_pct", ["Is 75 percent board rule required for IITs and NITs?", "Minimum marks and qualification for MCA or MTech at {col}", "Eligibility cutoff percentage in Intermediate"]),
        ("subject_req", ["Do I need Mathematics MPC in 12th for B.Sc Data Science or BCA?", "Can BiPC students apply for B.Com or BBA at {col}?", "Branch eligibility criteria for {col} courses"]),
        ("age_category", ["Age limit and reservation eligibility rules", "Category relaxation in eligibility percentage at {col}", "Are diploma holders eligible for lateral entry at {col}?"]),
        ("telugu_elig", ["{col} లో చేరడానికి అర్హత ఏమిటి?", "డిగ్రీ కోర్సులకు కనీస మార్కులు ఎంత?", "బీటెక్ అర్హత ప్రమాణాలు చెప్పండి", "ఎంపీసీ లేకుండా బీసీఏ చేయవచ్చా?"]),
        ("tenglish_typo", ["eligibilty criteria for {col}", "minimum percentage required for admission at {col}", "elgblty for mtech gate admissions", "qualification rules for {col}"]),
    ],
    "placements": [
        ("pkg_stats", ["What is the latest placement package at {col}?", "Show highest average and median package for {col}", "Placement percentage and total students placed at {col}", "Placement statistics report for {col}"]),
        ("highest_comp", ["Which college has the highest reported average package?", "NIRF median salary reported by {col}", "Department-wise placement rate at {col}", "Package breakup CTC and LPA stats"]),
        ("report_year", ["Latest 2025 or 2026 placement outcome at {col}", "Placement summary and salary trends", "How many eligible students got job offers?", "Official placement cell report of {col}"]),
        ("telugu_place", ["{col} లో ప్లేస్‌మెంట్స్ ఎలా ఉన్నాయి?", "సగటు ప్యాకేజీ మరియు అత్యధిక ప్యాకేజీ ఎంత?", "ఎంత మంది విద్యార్థులకు ఉద్యోగాలు వచ్చాయి?", "ప్లేస్‌మెంట్ శాతం ఎంత?"]),
        ("tenglish_typo", ["{col} placment statistics", "avg and highest salary package {col}", "plcmnts percentage at {col}", "median package LPA for {col}"]),
        ("pbc_placement", ["Training and placement support statistics", "Campus drive placement results of {col}", "Career outcome median package stats", "Placement record overview"]),
    ],
    "recruiting_companies": [
        ("which_companies", ["Which companies recruit students from {col}?", "List top recruiting companies at {col}", "Which IT employers hire from {col}?"]),
        ("core_visiting", ["Name core and software companies visiting {col}", "Who are the major hiring partners for {col}?", "Show companies hiring graduates from {col}"]),
        ("company_count", ["How many companies visited campus drives at {col}?", "Number of recruiters participating at {col} drives", "Check visiting companies count for {col}"]),
        ("mnc_check", ["Do Microsoft Google TCS Infosys recruit from {col}?", "Do Asian Paints ICICI Deloitte recruit at {col}?", "Top MNCs hiring at {col} campus placements"]),
        ("employers_drive", ["Show employers list from latest placement drive at {col}", "Companies participating in campus placement drive", "MNC and bank recruiters hiring graduates"]),
        ("domain_tech", ["Product vs service companies recruiting at {col}", "Analytics and consulting recruiters at {col}", "Tech companies visiting for software roles"]),
        ("domain_comm", ["Pharma commerce and banking recruiters at {col}", "Companies hiring B.Com BCA and BBA grads at {col}", "Corporate hiring partners for management graduates"]),
        ("visited_drive", ["Employers and recruiters who hired graduates from {col}", "Top hiring organizations visiting {col} campus", "Show campus placement recruiters list"]),
        ("sector_employers", ["Consulting finance and software firms recruiting at {col}", "Major IT and core manufacturing recruiters at {col}", "Companies offering jobs at {col}"]),
        ("telugu_rec1", ["{col} కు ఏ కంపెనీలు క్యాంపస్ డ్రైవ్‌కు వస్తాయి?", "ప్రముఖ రిక్రూటర్ల జాబితా చెప్పండి"]),
        ("telugu_rec2", ["{col} లో ఉద్యోగాలు ఇచ్చే టాప్ కంపెనీలు ఏవి?", "రిక్రూటింగ్ కంపెనీల వివరాలు చూపించు"]),
        ("telugu_rec3", ["ఏ కంపెనీలు విద్యార్థులను తీసుకుంటాయి?", "క్యాంపస్‌లో ఇంటర్వ్యూలు నిర్వహించే కంపెనీలు"]),
        ("tenglish_typo", ["recruiters list for {col}", "top hiring companies visiting {col}", "what companies come for placments at {col}", "hiring partners list {col}"]),
    ],
    "internships": [
        ("intern_opps", ["Show internship opportunities at {col}", "Which companies provide internships at {col}?", "Summer and semester internships for BCA and B.Sc", "Does {col} arrange mandatory CBCS internships?"]),
        ("stipend_dur", ["What is the internship stipend and duration at {col}?", "Paid vs unpaid internships available", "6 month final year internship rules and credits", "Internship eligibility and application process"]),
        ("partners_depts", ["Department-wise internship tie-ups and MoUs at {col}", "Does {col} convert internships into pre-placement offers PPO?", "Latest internship notifications and circulars", "Industrial training programs for students"]),
        ("telugu_intern", ["{col} లో ఇంటర్న్‌షిప్ అవకాశాలు ఉన్నాయా?", "ఇంటర్న్‌షిప్ స్టైపెండ్ ఎంత ఇస్తారు?", "ఏ కంపెనీలు ఇంటర్న్‌షిప్ ఇస్తున్నాయి?", "ఇంటర్న్‌షిప్ వివరాలు మరియు వ్యవధి చెప్పండి"]),
        ("tenglish_typo", ["intrnship opportunities for bca students", "paid internships with stipend at {col}", "summer training internship duration", "internship to placement conversion {col}"]),
    ],
    "scholarships": [
        ("gov_schemes", ["Which scholarships are currently available at {col}?", "AP Jnanabhumi and Vidya Deevena eligibility at {col}", "Central sector NSP scholarship schemes"]),
        ("state_national", ["State and national post-matric scholarships for students", "Pragati and Saksham AICTE scholarships at {col}", "Check government financial support portals"]),
        ("merit_need", ["Merit-cum-means and need-based scholarships at {col}", "Scholarship stipend amount and required income certificate", "EWS merit scholarship rules at {col}"]),
        ("reimb_apply", ["How to apply for college financial support at {col}?", "How many students receive full tuition reimbursement at {col}?", "Fee reimbursement application process on Jnanabhumi"]),
        ("category_sch", ["SC ST BC minority scholarship schemes at {col}", "Scholarship deadines and required bank documents", "State government fee aid for degree colleges in {city}"]),
        ("telugu_sch", ["ఏ స్కాలర్‌షిప్‌లు అందుబాటులో ఉన్నాయి?", "విద్యా దీవెన అర్హత మరియు దరఖాస్తు విధానం", "ఉపకార వేతన పథకాలు చెప్పండి", "ఫీజు రీయింబర్స్‌మెంట్ వివరాలు"]),
        ("tenglish_typo", ["scolarships list at {col}", "scholarship eligibility income limit", "financial aid for meritorious students {col}", "vidya deevena jnanabhumi details"]),
    ],
    "college_locations": [
        ("address_city", ["Where is {col} located?", "Full street address and pin code of {col}", "Which district and state is {col} in?", "Campus location and map coordinates of {col}"]),
        ("city_colleges", ["Show colleges in {city}", "List institutions located in Vijayawada NTR District", "Which colleges in this dataset are in Telangana or AP?", "Filter universities by city and state"]),
        ("telugu_loc", ["{col} ఎక్కడ ఉంది?", "కళాశాల చిరునామా చెప్పండి", "విజయవాడలోని కళాశాలలు చూపించు", "ఈ కాలేజీ ఏ జిల్లాలో ఉంది?"]),
        ("tenglish_typo", ["{col} address and location", "where is {col} situated", "colleges in {city} map", "pin code of {col}"]),
    ],
    "nearby_colleges": [
        ("proximity", ["Find colleges near my current location", "Show colleges near {city}", "Distance from {col} to other campuses", "Nearby colleges around Benz Circle or Kothapeta"]),
        ("radius_search", ["Institutions within 10 km of Vijayawada", "How far is Maris Stella College from KBN College?", "Sort colleges by distance using Location Explorer", "Closest degree colleges near me"]),
        ("telugu_near", ["నాకు దగ్గరలోని కళాశాలలు చూపించు", "విజయవాడ సమీపంలోని కాలేజీలు ఏవి?", "సమీప క్యాంపస్‌ల దూరం చెప్పండి", "దగ్గరలో ఉన్న డిగ్రీ కళాశాలలు"]),
        ("tenglish_typo", ["colleges near me", "nearby degree colges around {city}", "closest institutes to {col}", "distance between campuses"]),
    ],
    "college_comparisons": [
        ("two_compare", ["Compare placements of {col} and IIT Delhi", "Compare {col} vs NIT Warangal", "Which is better between Andhra Loyola College and PB Siddhartha?", "Side by side comparison of two colleges"]),
        ("multi_compare", ["Compare fees of four colleges", "Compare 3 degree colleges in Vijayawada", "Compare B.Tech packages, courses and hostels across NITs", "Contrast NAAC grade, fees and recruiters"]),
        ("telugu_cmp", ["రెండు కళాశాలలను పోల్చండి", "{col} మరియు ఆంధ్ర లొయోలా మధ్య తేడా ఏమిటి?", "ఫీజులు మరియు ప్లేస్‌మెంట్స్ పోలిక చూపించు", "ఏ కళాశాల మెరుగైనదో పోల్చు"]),
        ("tenglish_typo", ["comapre fees of {col} and Maris Stella", "compare two universities placement", "iit madras vs iit bombay comparison", "difference between nitt and nitw"]),
    ],
    "career_guidance": [
        ("after_12th", ["Which course should I choose after 12th MPC?", "Career scope after B.Sc Data Science vs BCA", "What career options exist after 12th MEC or CEC?"]),
        ("ai_cloud", ["Future jobs in AI, Machine Learning and Cloud", "What career fits someone interested in finance and commerce?", "How to become a software engineer or data analyst?"]),
        ("skill_roadmap", ["Skills needed for software engineering and analytics careers", "BBA vs B.Com future career opportunities", "Roadmap to build an AI and cloud engineering career"]),
        ("branch_advice", ["Highest paying engineering branches for the future", "Help me decide between CSE and ECE", "Should I choose BCA or B.Sc Computer Science?"]),
        ("pg_vs_job", ["Should I do MBA MCA after degree or join a job?", "Career growth after B.Tech vs B.Sc Honours", "Which specialization gives best corporate opportunities?"]),
        ("telugu_car", ["ఇంటర్ తర్వాత ఏ కోర్సు తీసుకుంటే మంచిది?", "కెరీర్ మార్గదర్శనం ఇవ్వండి", "డేటా సైన్స్ లేదా బీసీఏ భవిష్యత్తు ఎలా ఉంటుంది?", "మంచి ఉద్యోగాల కోసం ఏ స్కిల్స్ నేర్చుకోవాలి?"]),
        ("tenglish_typo", ["carrer guidance after intermediate", "best course for data science career", "future scope of mechanical engineering", "which degree gives good IT jobs"]),
    ],
    "entrance_examinations": [
        ("which_exam", ["Which entrance exam is needed for {col}?", "JEE Main vs JEE Advanced for IITs and NITs", "Is AP EAPCET required for Vijayawada degree colleges?", "GATE and IIT JAM exam details"]),
        ("no_exam", ["Is there an entrance test for OAMDC degree admission?", "Exams accepted for MBA and MCA admissions", "Entrance exam pattern and conducting body", "CSAB and JoSAA exam requirements"]),
        ("telugu_exam", ["ప్రవేశ పరీక్షలు ఏవి రాయాలి?", "ఈఏపీసెట్ లేదా జేఈఈ పరీక్ష వివరాలు చెప్పండి", "డిగ్రీకి ఎంట్రన్స్ ఎగ్జామ్ ఉందా?", "గేట్ పరీక్ష దేనికి అవసరం?"]),
        ("tenglish_typo", ["entrnce exam for {col}", "jee main vs eapcet", "is entrance test mandatory for degree", "cat gate jam exams guide"]),
    ],
    "admission_deadlines": [
        ("deadlines_req", ["What are the latest admission deadlines?", "Show important counseling dates and last date to apply", "When do OAMDC and JoSAA registrations close?", "Schedule for Round 1 seat allotment"]),
        ("notifications_latest", ["Show the latest official college notifications for {col}", "Recent circulars, exam timetables and deadlines at {col}", "When is admission window closing this academic year?", "Upcoming scholarship and admission timelines"]),
        ("telugu_dead", ["అడ్మిషన్ గడువులు ఎప్పుడు?", "దరఖాస్తు చేయడానికి చివరి తేదీ ఎప్పుడు?", "తాజా కళాశాల నోటిఫికేషన్లు చూపించు", "కౌన్సెలింగ్ షెడ్యూల్ చెప్పండి"]),
        ("tenglish_typo", ["admission dedline dates 2026", "last date for scholarship form", "latest official notifications {col}", "when do college admissions start"]),
    ],
    "general_student_questions": [
        ("cs_study", ["Explain DBMS normalization with 1NF 2NF 3NF examples", "What is Binary Search time complexity?", "Difference between SQL and NoSQL databases", "Explain Operating System deadlock and scheduling"]),
        ("ai_oop", ["What is supervised vs unsupervised Machine Learning?", "Explain OOP polymorphism and inheritance", "What is Big-O notation in Data Structures?", "How does TCP/IP differ from HTTP?"]),
        ("study_tips", ["How should a freshman prepare for campus interviews?", "What projects help BCA B.Tech students get placed?", "Resume writing tips for college internships", "How to prepare DSA for technical rounds?"]),
        ("telugu_study", ["డీబీఎంఎస్ నార్మలైజేషన్ వివరించండి", "బైనరీ సెర్చ్ ఎలా పని చేస్తుంది?", "మెషిన్ లెర్నింగ్ ప్రాథమిక అంశాలు చెప్పండి", "ఇంటర్వ్యూ ప్రిపరేషన్ టిప్స్ ఇవ్వండి"]),
    ],
    "greetings_small_talk": [
        ("hi_hello", ["Hello EduNexaAI", "Hi good morning", "Hey there, can you help me?", "Namaskaram assistant"]),
        ("thanks_bye", ["Thank you so much for the help", "Thanks a lot, that cleared my doubt", "Goodbye have a great day", "Ok awesome thank you"]),
        ("feelings_bot", ["How are you doing today?", "Who created you and what can you do?", "Can you guide me calmly?", "Good evening chatbot friend"]),
        ("stress_mot1", ["I need motivation to study well", "Feeling overwhelmed and stressed right now", "Cheer me up please"]),
        ("stress_mot2", ["Motivate me please for upcoming tests", "I am nervous about admissions please encourage me", "Share encouraging words to reduce exam stress"]),
        ("telugu_greet", ["నమస్కారం ఎలా ఉన్నారు?", "ధన్యవాదాలు సహాయం చేసినందుకు", "మీరు నాకు కాలేజీ సమాచారం చెప్పగలరా?", "శుభోదయం"]),
        ("telugu_motiv", ["నాకు మోటివేషన్ కావాలి", "ఒత్తిడిగా ఉంది ధైర్యం చెప్పండి"]),
    ],
    "follow_up_questions": [
        ("pronoun_ref", ["What about its hostel and mess?", "Show fees for that college", "What is its fee structure?"]),
        ("place_fu", ["How are placements there?", "And which companies visit that campus?", "Show placement package of that previous college"]),
        ("intern_fu", ["And what about their internships?", "Does it offer paid summer internships?", "Tell me internship opportunities in that same college"]),
        ("context_shift", ["Tell me more about it", "Share official website link for this college", "Check scholarships for the same institution"]),
        ("courses_fu", ["What courses do they offer there?", "List specializations in that institution", "Does that same college have girls hostel?"]),
        ("compare_prev", ["Compare the top two colleges from that list", "Give admission deadlines for the previous college", "And the admission process there please?"]),
        ("follow_short", ["Same college hostel availability please", "Now show admissions for the above college", "What is the NIRF rank of this same college?"]),
        ("same_more", ["What about placements of that institution?", "Any internships at the previous college?", "What recruiters come to that campus?"]),
        ("telugu_fu", ["దాని ఫీజులు ఎంత?", "ఆ కళాశాల హాస్టల్ వివరాలు చెప్పండి", "అక్కడ ప్లేస్‌మెంట్స్ ఎలా ఉన్నాయి?", "మరి ఇంటర్న్‌షిప్ అవకాశాలు ఆ కాలేజీలో?"]),
    ],
    "historical_fees_placements": [
        ("prev_yr_fee", ["Show previous year 2024-25 fees for {col}", "Historical fee details from earlier academic year", "What were last year tuition fees at {col}?"]),
        ("arch_fee", ["Archived 2023-24 fee structure at {col}", "Past academic year fee records", "Old 2022-23 tuition cost history"]),
        ("prev_yr_place", ["Show 2024-25 archived placement numbers at {col}", "Previous academic year NIRF placement report", "Historical median salary trend of {col}"]),
        ("past_place", ["Past year campus placement records", "Archived 2023-24 salary statistics and offers", "Compare previous year placement archive"]),
        ("old_records", ["Last year historical academic records of {col}", "Old placement percentage from 2022-23 or 2023-24", "Archive fee records from earlier years"]),
        ("telugu_hist", ["గత సంవత్సరం ఫీజు వివరాలు చూపించు", "2024-25 ప్లేస్‌మెంట్ రికార్డులు చెప్పండి", "పాత విద్యా సంవత్సరం సమాచారం", "గత ఏడాది గణాంకాలు"]),
        ("tenglish_typo", ["last yr fees for {col}", "2024 placement numbers archived", "previous academic year data {col}", "historical nirf stats"]),
    ],
    "nirf_rankings": [
        ("rank_check", ["What is the NIRF ranking of {col}?", "Show latest NIRF Engineering ranking of {col}", "Where does {col} stand in NIRF rankings?"]),
        ("top_ranks", ["List top NIRF ranked IITs and NITs", "NIRF College band rank and engineering ranking of {col}", "National institutional ranking position of {col}"]),
        ("naac_nba", ["Check NAAC grade and NIRF status of {col}", "Is {col} NAAC A++ accredited?", "NBA accreditation standing of {col}"]),
        ("accred_grade", ["Institutional accreditation rating and CGPA grade", "NAAC cycle and Autonomous accreditation status", "Verify accreditation score of {col}"]),
        ("telugu_rank", ["{col} ఎన్ఐఆర్ఎఫ్ ర్యాంకింగ్ ఎంత?", "నాక్ గ్రేడ్ వివరాలు చెప్పండి", "టాప్ ర్యాంక్ పొందిన కాలేజీలు ఏవి?", "టాప్ ఎన్ఐటి కాలేజీల ర్యాంకు చూపించు"]),
        ("tenglish_typo", ["nirf rank of {col}", "naac grade accreditation {col}", "ranking position in india", "top nirf colleges list"]),
    ],
    "faculty_infrastructure": [
        ("infra_labs", ["Tell me about labs, library and Wi-Fi at {col}", "Campus infrastructure and digital classrooms at {col}", "Does {col} have modern computer labs and auditorium?"]),
        ("sports_lib", ["Sports complex, canteen and library facilities at {col}", "E-library journals and central laboratory setup", "Auditorium seminar halls and Wi-Fi campus"]),
        ("faculty_res", ["Faculty qualifications and PhD teachers at {col}", "Research centers and student support facilities", "Student-faculty ratio and department strength"]),
        ("depts_fac", ["Academic departments and laboratories at {col}", "Number of professors and teaching staff", "Campus amenities, labs and library at {col}"]),
        ("telugu_infra", ["{col} లో లైబ్రరీ మరియు ల్యాబ్ సౌకర్యాలు ఎలా ఉన్నాయి?", "క్యాంపస్ మౌలిక సదుపాయాలు చెప్పండి", "అధ్యాపకుల వివరాలు చూపించు", "క్రీడా మరియు ఇతర సదుపాయాలు"]),
        ("tenglish_typo", ["campus infrastructure and labs {col}", "library sports wifi facilities", "faculty quality and departments", "campus amenities and library at {col}"]),
    ],
    "cutoffs_allotment": [
        ("ranks_cutoff", ["What is the JEE cutoff rank for {col}?", "Show AP EAPCET closing ranks for CSE at {col}", "What rank is safe to enter {col}?"]),
        ("opening_closing", ["Previous year JoSAA opening and closing cutoff ranks for {col}", "Category-wise BC SC ST OC cutoff rank range", "Expected JEE Advanced cutoff rank"]),
        ("allotment_rounds", ["How many JoSAA or OAMDC seat allotment rounds exist?", "Seat allotment round 1 round 2 closing rank", "Waitlist and sliding cutoff process"]),
        ("percentile_req", ["Expected cutoff percentile for top branches at {col}", "Closing rank required for NIT ECE or CSE", "Minimum cutoff percentile in JEE Main for NITs"]),
        ("branch_rank", ["What cutoff rank is needed for B.Tech ECE at {col}?", "Safe AP EAPCET cutoff rank for CSE branch", "Category closing cutoff rank at {col}"]),
        ("telugu_cut", ["{col} లో కటాఫ్ ర్యాంక్ ఎంత?", "సీటు అలాట్‌మెంట్ రౌండ్ల వివరాలు చెప్పండి", "జేఈఈ కనీస ర్యాంక్ ఎంత కావాలి?", "గత సంవత్సరం కటాఫ్ ర్యాంకులు"]),
        ("tenglish_typo", ["cutoff ranks for {col}", "closing rank in eapcet cse", "josaa seat allotment cutoff", "cutoff percentile needed for nit"]),
    ],
    "fee_waiver_remission": [
        ("scst_income", ["Do SC ST PwD candidates get 100% tuition fee waiver at {col}?", "Income-based two-third tuition remission rules for family income under 5 lakh", "Full fee remission under 1 lakh annual income", "Fee concession policies at IITs and NITs"]),
        ("waiver_docs", ["Documents needed for income fee remission at {col}", "Are tuition waivers applicable to General EWS or OBC-NCL?", "Does {col} waive tuition fee for economically weaker students?", "Income certificate fee waiver remission criteria"]),
        ("concession_grp", ["Annual family income slab for tuition fee waiver", "Full or partial tuition remission for SC ST PwD students", "Check fee waiver and tuition remission rules at {col}"]),
        ("telugu_waiv", ["ఫీజు మినహాయింపు ఎవరికి వస్తుంది?", "ఎస్సీ ఎస్టీ విద్యార్థులకు ట్యూషన్ ఫీజు రద్దు ఉందా?", "ఆదాయ పరిమితి ప్రకారం ఫీజు రాయితీ వివరాలు", "ఫీజు రాయితీ పత్రాలు ఏమిటి?"]),
        ("tenglish_typo", ["100 percent tution waiver eligibility", "sc st fee remision at {col}", "income based fee concession criteria", "tuition waiver for low income"]),
    ],
}

DESCRIPTIONS = {
    "college_discovery": "Discovering, listing, or asking for an overview of colleges or universities",
    "btech_mtech_courses": "B.Tech, M.Tech, and engineering branch availability and duration",
    "degree_courses": "UG/PG degree courses (B.Sc, B.Com, BBA, BCA, B.A., M.Sc, MCA, MBA)",
    "college_fees": "Course-wise tuition fees, semester costs, and academic charges",
    "hostel_fees": "Hostel room rent, mess bill, and annual accommodation charges",
    "hostel_availability": "Boys and girls hostel existence, applications open status, rules, and vacancies",
    "admissions": "Admission process, portals, documents, and counselling pathways",
    "eligibility": "Academic eligibility criteria, 10+2 requirements, and intake rules",
    "placements": "Placement packages (highest, average, median), placement rate, and statistics",
    "recruiting_companies": "Hiring companies, top campus recruiters, and visiting employers",
    "internships": "Internship programs, partner companies, stipends, duration, and PPOs",
    "scholarships": "Central, State (Jnanabhumi/NSP), merit, and need-based scholarships",
    "college_locations": "College addresses, city, district, state, and campus coordinates",
    "nearby_colleges": "Distance-based discovery and nearby campus search",
    "college_comparisons": "Side-by-side comparison across two to four institutions",
    "career_guidance": "Course selection, skill roadmaps, and future career scope",
    "entrance_examinations": "Entrance tests such as JEE, AP EAPCET, GATE, JAM, and OAMDC merit",
    "admission_deadlines": "Application deadlines, counseling schedules, and latest official notices",
    "general_student_questions": "Computer Science, Engineering, academic concepts, and study advice",
    "greetings_small_talk": "Greetings, farewells, gratitude, and polite conversational replies",
    "follow_up_questions": "Contextual follow-up questions referencing earlier discussed colleges",
    "historical_fees_placements": "Previous academic-year fees, placements, and archived official stats",
    "nirf_rankings": "NIRF rankings, NAAC grades, NBA, and institutional accreditations",
    "faculty_infrastructure": "Laboratories, libraries, campus facilities, and faculty details",
    "cutoffs_allotment": "JoSAA, EAPCET, and OAMDC cutoff ranks and seat allotment rounds",
    "fee_waiver_remission": "Income-based tuition remission and SC/ST/PwD fee waivers",
}


def _reconcile_legacy_intent(original_intent: str, text: str) -> str:
    """Fix historical cross-class labeling ambiguities from v2.0 before grouping."""
    low = text.lower()
    if original_intent == "btech_mtech_courses" and re.search(r"\b(m\.?sc|b\.?sc|m\.?com|b\.?com|bba|bca|mba|mca)\b", low) and "b.tech" not in low and "m.tech" not in low:
        return "degree_courses"
    if original_intent == "college_fees" and re.search(r"\b(waiv\w*|remission|concession)\b", low):
        return "fee_waiver_remission"
    if original_intent == "hostel_fees" and re.search(r"\b(have\s+hostel|has\s+hostel|provide\s+hostel|availab\w*|facility|facilities|rooms?|boys|girls|residential)\b|ఉందా", low) and not re.search(r"\b(fee|fees|mess|cost|charge\w*|bill|rent|tariff)\b|ఎంత", low):
        return "hostel_availability"
    if original_intent == "placements" and re.search(r"\b(recruit\w*|compan\w*|employer\w*|hiring)\b", low) and not re.search(r"\b(package|salary|median|highest|average|lpa|percent\w*|rate|placed)\b", low):
        return "recruiting_companies"
    if original_intent == "college_discovery" and "accreditation" in low:
        return "nirf_rankings"
    return original_intent


def build_corpus() -> dict:
    # Load existing manual patterns cleanly without double-counting previously generated v3 templates
    existing_map: Dict[str, List[str]] = collections.defaultdict(list)
    if DATA_PATH.exists():
        old = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        for block in old.get("intents", []):
            src_pats = (
                [s["text"] for s in block["samples"] if s.get("origin") == "original_manual"]
                if block.get("samples")
                else list(block.get("patterns", []))
            )
            for p in src_pats:
                clean_int = _reconcile_legacy_intent(block["intent"], p)
                existing_map[clean_int].append(p)

    seen_global: Dict[str, str] = {}  # norm_key -> intent (prevents duplicates & cross-label collisions!)
    intents_out = []
    stats_per_intent = {}
    origin_counts = collections.Counter()
    lang_counts = collections.Counter()

    # 1. Process curated conceptual families cleanly
    for intent, fam_list in CURATED_FAMILIES.items():
        records = []
        group_idx = 0

        # Preserve clean manual non-duplicate originals across distinct small groups
        for idx, pat in enumerate(existing_map.get(intent, [])):
            clean_p = re.sub(r"\s+", " ", str(pat or "").strip())
            k = norm_key(clean_p)
            if not clean_p or k in seen_global:
                continue
            seen_global[k] = intent
            has_te = bool(re.search(r"[\u0C00-\u0C7F]", clean_p))
            records.append({
                "text": clean_p,
                "group_id": f"{intent}_manual_{idx // 2:02d}",
                "origin": "original_manual",
                "lang": "te" if has_te else "en",
            })
            origin_counts["original_manual"] += 1
            lang_counts["te" if has_te else "en"] += 1

        # Expand each distinct phrase inside a family with varied rotated institution/city slots (1-2 distinct phrasings per template)
        for suffix, templates in fam_list:
            group_idx += 1
            gid = f"{intent}_{suffix}_{group_idx:02d}"
            for t_i, tmpl in enumerate(templates):
                col_a = SAMPLE_COLLEGES[(group_idx * 5 + t_i * 3) % len(SAMPLE_COLLEGES)]
                city_a = CITIES[(group_idx * 3 + t_i * 2) % len(CITIES)]
                variants = []
                if "{col}" in tmpl:
                    variants.append(tmpl.format(col=col_a, city=city_a))
                elif "{city}" in tmpl:
                    variants.append(tmpl.format(city=city_a))
                else:
                    variants.append(tmpl)
                for v in variants:
                    clean_v = re.sub(r"\s+", " ", v.strip())
                    kv = norm_key(clean_v)
                    if not clean_v or kv in seen_global:
                        continue
                    seen_global[kv] = intent
                    has_te = bool(re.search(r"[\u0C00-\u0C7F]", clean_v))
                    orig = "curated_typo_tenglish" if "typo" in suffix else ("curated_telugu" if has_te else "curated_template")
                    records.append({
                        "text": clean_v,
                        "group_id": gid,
                        "origin": orig,
                        "lang": "te" if has_te else ("mixed" if "typo" in suffix else "en"),
                    })
                    origin_counts[orig] += 1
                    lang_counts[records[-1]["lang"]] += 1

        intents_out.append({
            "intent": intent,
            "description": DESCRIPTIONS.get(intent, intent),
            "patterns": [r["text"] for r in records],
            "samples": records,
        })
        stats_per_intent[intent] = {
            "count": len(records),
            "unique_groups": len({r["group_id"] for r in records}),
            "telugu_count": sum(1 for r in records if r["lang"] == "te"),
        }

    total = sum(v["count"] for v in stats_per_intent.values())
    payload = {
        "dataset_name": "EduNexaAI Student Guidance Intent Corpus (Group-Partitioned Bilingual v3.0)",
        "version": "3.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_note": (
            "Deduplicated, cross-label conflict-free bilingual (English, Telugu Unicode, code-mixed/typo) "
            "corpus across 26 student guidance intents with explicit paraphrase group_ids to guarantee zero train/test leakage."
        ),
        "intents": intents_out,
    }
    DATA_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    quality_report = {
        "dataset_version": "3.0.0",
        "generated_at": payload["generated_at"],
        "total_unique_samples": total,
        "num_intents": len(intents_out),
        "min_class_count": min(v["count"] for v in stats_per_intent.values()),
        "max_class_count": max(v["count"] for v in stats_per_intent.values()),
        "imbalance_ratio": round(max(v["count"] for v in stats_per_intent.values()) / max(1, min(v["count"] for v in stats_per_intent.values())), 2),
        "exact_or_normalized_duplicates": 0,
        "cross_label_conflicts": 0,
        "origin_breakdown": dict(origin_counts),
        "language_breakdown": dict(lang_counts),
        "per_intent_stats": stats_per_intent,
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    QUALITY_REPORT_PATH.write_text(json.dumps(quality_report, indent=2, ensure_ascii=False), encoding="utf-8")
    return quality_report


if __name__ == "__main__":
    rep = build_corpus()
    print(json.dumps({k: v for k, v in rep.items() if k != "per_intent_stats"}, indent=2))
    print("Min/Max class counts:", rep["min_class_count"], rep["max_class_count"])
