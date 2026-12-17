import streamlit as st
import requests
from bs4 import BeautifulSoup
import pandas as pd
import re
import time
import PyPDF2
import streamlit.components.v1 as components
import urllib3
import base64
import json

# Disable SSL Warnings for University Websites
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- PAGE CONFIGURATION ---
st.set_page_config(page_title="MKBU Merit List Generator", page_icon="🎓", layout="wide")

# --- CUSTOM CSS FOR STYLING ---
st.markdown("""
    <style>
    .main-header { font-size: 2.5rem; font-weight: 800; color: #1E3A8A; text-align: center; margin-bottom: 0px; }
    .sub-header { font-size: 1.1rem; color: #64748B; text-align: center; margin-bottom: 30px; }
    .stProgress .st-bo { background-color: #2563EB; }
    .success-msg { color: #16A34A; font-weight: bold; }
    .error-msg { color: #DC2626; font-weight: bold; }
    </style>
""", unsafe_allow_html=True)

st.markdown('<p class="main-header">🎓 MKBU Smart Merit App</p>', unsafe_allow_html=True)
st.markdown('<p class="sub-header">Upload Seat Number PDFs to Auto-Generate Sorted Merit Lists (For ALL Departments)</p>', unsafe_allow_html=True)

# --- SESSION STATE (MEMORY) INIT ---
if 'fetch_done' not in st.session_state:
    st.session_state.fetch_done = False
    st.session_state.results_data = []
    st.session_state.df = pd.DataFrame()

# --- APP LOGIC ---
URL = "https://mkbhavuni.edu.in/bhavuni_result/result.php"

# File Uploader
uploaded_files = st.file_uploader("Upload PDF Files (Any Department / Course)", type="pdf", accept_multiple_files=True)

if uploaded_files:
    # 🚀 DATA FETCHING BLOCK
    if st.button("🚀 Fetch Results & Generate Merit List", type="primary", use_container_width=True):
        
        extracted_students = []
        
        # 1. READ PDFs AND EXTRACT SEAT NOS & SIDs
        with st.spinner("Extracting Data from PDFs..."):
            for file in uploaded_files:
                pdf_reader = PyPDF2.PdfReader(file)
                full_text = ""
                for page in pdf_reader.pages:
                    full_text += page.extract_text() + " "
                
                # Dynamic Course Name Detection from Filename
                f_low = file.name.lower()
                course = "Department"
                
                if "botany" in f_low: course = "Botany"
                elif "zoology" in f_low: course = "Zoology"
                elif "microbiology" in f_low: course = "Microbiology"
                elif "chemistry" in f_low: course = "Chemistry"
                elif "physics" in f_low: course = "Physics"
                elif "math" in f_low: course = "Mathematics"
                elif "b.com" in f_low: course = "B.Com"
                elif "b.a" in f_low: course = "B.A"
                elif "b.sc" in f_low: course = "B.Sc"
                else:
                    clean_name = re.sub(r'[^a-zA-Z\s]', '', file.name.replace('.pdf', ''))
                    words = clean_name.split()
                    if words:
                        course = words[0].capitalize()

                # --- SUPER SMART EXTRACTION LOGIC ---
                clean_text = re.sub(r'\s+', ' ', full_text)
                
                sid_matches = list(re.finditer(r'(?<!\d)\d{10,14}(?!\d)', clean_text))
                seat_matches = list(re.finditer(r'(?<!\d)\d{6,8}(?!\d)', clean_text))
                
                # SEQUENTIAL PAIRING LOGIC
                sids = [m.group() for m in sorted(sid_matches, key=lambda x: x.start())]
                seats = [m.group() for m in sorted(seat_matches, key=lambda x: x.start())]
                
                min_len = min(len(sids), len(seats))
                for i in range(min_len):
                    sid = sids[i]
                    seat = seats[i]
                    if not any(s['sid'] == sid for s in extracted_students):
                        extracted_students.append({"seat": seat, "sid": sid, "course": course})

        total_students = len(extracted_students)
        
        if total_students == 0:
            st.error("❌ No valid Seat Numbers or SIDs found. Ensure the PDF contains University formatting.")
        else:
            st.success(f"✅ Successfully extracted {total_students} accurate pairs! Starting stable fetch process...")
            
            # 2. FETCH RESULTS FROM UNIVERSITY SERVER
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            results_data = []
            
            # CONNECTION STABILITY FIX
            session = requests.Session()
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Content-Type': 'application/x-www-form-urlencoded',
                'Referer': URL
            }
            
            try:
                # SSL Verify False for University websites to prevent blockage
                session.get(URL, headers=headers, timeout=15, verify=False)
            except:
                pass
            
            for idx, student in enumerate(extracted_students):
                seat_no = student['seat']
                sid = student['sid']
                course = student['course']
                
                progress = int(((idx) / total_students) * 100)
                progress_bar.progress(progress)
                status_text.text(f"Fetching result for {course} Seat: {seat_no} ({idx+1}/{total_students})")
                
                try:
                    payload = {
                        'sid': sid,
                        'seat_no': seat_no,
                        'search_seat_no': 'View Result'
                    }
                    
                    response = None
                    for attempt in range(3): 
                        try:
                            response = session.post(URL, data=payload, headers=headers, timeout=20, verify=False)
                            if response.status_code == 200:
                                break
                        except requests.exceptions.RequestException:
                            time.sleep(2)
                    
                    if response and response.status_code == 200:
                        soup = BeautifulSoup(response.text, 'html.parser')
                        
                        name_label = soup.find(string=re.compile(r"Student Name", re.IGNORECASE))
                        if name_label:
                            name_node = name_label.find_next('td')
                            name = " ".join(name_node.text.split()) if name_node else "Name Not Found"
                        else:
                            name = "Name Not Found"
                            
                        # --- PARSE SUBJECT-WISE TABLE (NEW NEP FORMAT) ---
                        subjects_list = []
                        sgpa_val = -1.0
                        sgpa_str = "N/A"
                        percentage_val = 0.0
                        percentage_str = "0%"
                        marks_string = "0 / 0"
                        total_obtained = 0
                        total_max = 0
                        total_credit = 0
                        total_cp = 0
                        result_status = "UNKNOWN"

                        # 1. Extract SGPA & Result Status from NEP marksheet text
                        page_text = " ".join(soup.get_text(" ").split())
                        sgpa_match = re.search(r'SGPA\s*[:\-]?\s*(\d+(?:\.\d+)?)', page_text, re.IGNORECASE)
                        if sgpa_match:
                            sgpa_val = float(sgpa_match.group(1))
                            sgpa_str = f"{sgpa_val:.2f}"

                        res_match = re.search(r'RESULT\s*[:\-]?\s*(PASS|FAIL|ATKT|RESERVED[^\s,]*|WITHHELD|ABSENT|U\.?F\.?M\.?)', page_text, re.IGNORECASE)
                        if res_match:
                            result_status = res_match.group(1).upper().strip()

                        # 2. Extract Subject-Wise Rows from Result Table
                        for tr in soup.find_all('tr'):
                            tds = [td.get_text(" ", strip=True) for td in tr.find_all(['td', 'th'])]
                            if not tds:
                                continue
                            row_upper = " ".join(tds).upper()

                            # Parse TOTAL row (NEP format)
                            if len(tds) >= 4 and (tds[0].upper() == 'TOTAL' or (len(tds) > 2 and tds[2].upper() == 'TOTAL') or ('TOTAL' in row_upper and 'GRAND TOTAL' not in row_upper and 'RESULT' not in row_upper)):
                                # Match numbers like 550/206 followed by 422
                                pair_matches = re.findall(r'(\d+)\s*/\s*(\d+)', row_upper)
                                all_nums = re.findall(r'\b\d+\b', row_upper)
                                if pair_matches:
                                    # Last max/min pair is usually Total Max/Min (e.g., 550/206)
                                    total_max = int(pair_matches[-1][0])
                                    # Obtained total is typically right after total_max/min
                                    after_pair = row_upper.split(pair_matches[-1][0] + "/" + pair_matches[-1][1])[-1] if (pair_matches[-1][0] + "/" + pair_matches[-1][1]) in row_upper else row_upper
                                    after_nums = re.findall(r'\b\d+\b', after_pair)
                                    if after_nums:
                                        total_obtained = int(after_nums[0])
                                    if len(after_nums) >= 2:
                                        total_cp = int(after_nums[-1])
                                    if all_nums and int(all_nums[0]) <= 60:
                                        total_credit = int(all_nums[0])
                                if total_max > 0 and total_obtained > 0:
                                    percentage_val = (total_obtained / total_max) * 100
                                    if percentage_val <= 100:
                                        percentage_str = f"{round(percentage_val, 2)}%"
                                        marks_string = f"{total_obtained} / {total_max}"
                                continue

                            # Parse Individual Subject Row (starts with 4-6 digit Subject Code)
                            if re.match(r'^\d{4,6}$', tds[0]) and len(tds) >= 8:
                                sub_code = tds[0]
                                sub_type = tds[1] if len(tds) > 1 else ""
                                sub_name = tds[2] if len(tds) > 2 else ""
                                # Clean subject name short label
                                short_name = sub_name.split('-')[0].strip() if '-' in sub_name else sub_name[:22].strip()
                                sub_key = f"{sub_code} {short_name}"

                                # Extract marks obtained, max, %, grade, GP, CP safely
                                pair_matches = re.findall(r'(\d+)\s*/\s*(\d+)', " ".join(tds[3:]))
                                sub_max = int(pair_matches[-1][0]) if pair_matches else 0
                                sub_obt = 0
                                sub_pct = 0.0
                                sub_grade = "-"
                                sub_gp = 0
                                sub_cp = 0

                                # Find percentage and obtained from cells after total max/min
                                if len(tds) >= 11:
                                    try:
                                        sub_obt = int(re.findall(r'\d+', tds[-5])[0]) if re.findall(r'\d+', tds[-5]) else 0
                                        sub_pct = float(re.findall(r'\d+(?:\.\d+)?', tds[-4])[0]) if re.findall(r'\d+(?:\.\d+)?', tds[-4]) else 0.0
                                        sub_grade = tds[-3].strip()
                                        sub_gp = int(re.findall(r'\d+', tds[-2])[0]) if re.findall(r'\d+', tds[-2]) else 0
                                        sub_cp = int(re.findall(r'\d+', tds[-1])[0]) if re.findall(r'\d+', tds[-1]) else 0
                                    except Exception:
                                        pass
                                elif sub_max > 0:
                                    nums_tail = re.findall(r'\d+(?:\.\d+)?', " ".join(tds[4:]))
                                    if nums_tail:
                                        for n in nums_tail:
                                            val = float(n)
                                            if val <= sub_max:
                                                sub_obt = int(val)
                                                break
                                        sub_pct = round((sub_obt / sub_max) * 100, 2)

                                if sub_max > 0 and sub_pct == 0.0 and sub_obt > 0:
                                    sub_pct = round((sub_obt / sub_max) * 100, 2)

                                subjects_list.append({
                                    "code": sub_code,
                                    "type": sub_type,
                                    "name": sub_name,
                                    "short": sub_key,
                                    "obtained": sub_obt,
                                    "max": sub_max,
                                    "marks": f"{sub_obt} / {sub_max}" if sub_max > 0 else "N/A",
                                    "pct": round(sub_pct, 2),
                                    "grade": sub_grade,
                                    "gp": sub_gp,
                                    "cp": sub_cp
                                })

                        # 3. Fallback to old CBCS 'GRAND TOTAL' row if NEP TOTAL wasn't found
                        if total_max == 0:
                            total_label = soup.find(lambda tag: tag.name in ['td', 'th'] and tag.text and "GRAND TOTAL" in tag.text.upper())
                            if total_label:
                                row = total_label.find_parent('tr')
                                cells = [c.text.strip() for c in row.find_all(['td', 'th']) if c.text.strip()]
                                result_status = cells[-1] if len(cells) > 0 else result_status
                                if any(err in result_status.upper() for err in ["RESERVED", "U.ST", "ABSENT", "U.F.M", "WITHHELD"]):
                                    percentage_val = -1.0
                                    percentage_str = "N/A"
                                    marks_string = "N/A"
                                    sgpa_val = -1.0
                                    sgpa_str = "N/A"
                                else:
                                    middle_text = " ".join(cells[1:-1])
                                    nums = re.findall(r'\d+', middle_text)
                                    if len(nums) >= 2:
                                        obtained = int(nums[-2])
                                        maximum = int(nums[-1])
                                        if maximum > 0:
                                            percentage_val = (obtained / maximum) * 100
                                            if percentage_val > 100:
                                                percentage_val = -1.0
                                                percentage_str = "N/A"
                                                marks_string = "N/A"
                                            else:
                                                percentage_str = f"{round(percentage_val, 2)}%"
                                                marks_string = f"{obtained} / {maximum}"
                                                total_obtained = obtained
                                                total_max = maximum

                        # Compute fallback SGPA display only if missing on RESERVED/FAIL
                        if any(err in result_status.upper() for err in ["RESERVED", "U.ST", "ABSENT", "U.F.M", "WITHHELD"]):
                            sgpa_val = -1.0
                            sgpa_str = "N/A"
                            percentage_val = -1.0
                            percentage_str = "N/A"
                            marks_string = "N/A"

                        results_data.append({
                            "Seat No": seat_no,
                            "Course": course,
                            "Name": name,
                            "Marks": marks_string,
                            "Obtained": total_obtained,
                            "Max": total_max,
                            "Percentage": round(percentage_val, 2),
                            "Percentage Str": percentage_str,
                            "SGPA": sgpa_val,
                            "SGPA Str": sgpa_str,
                            "Credit": total_credit,
                            "CP": total_cp,
                            "Status": result_status,
                            "Subjects": subjects_list
                        })
                    else:
                        err_reason = f"HTTP {response.status_code}" if response else "Timeout/Blocked"
                        st.warning(f"Failed to load {seat_no} - {err_reason}")
                        
                except Exception as e:
                    st.error(f"Error fetching {seat_no}: {str(e)}")
                
                time.sleep(0.8)
            
            progress_bar.progress(100)
            status_text.text("All results fetched successfully!")
            
            # Save to Session State (Memory)
            if results_data:
                st.session_state.results_data = results_data
                df = pd.DataFrame(results_data)
                # Sort by SGPA first, then Percentage as tie-breaker
                df = df.sort_values(by=["SGPA", "Percentage"], ascending=[False, False]).reset_index(drop=True)
                df['Rank'] = df.index + 1 
                st.session_state.df = df
                st.session_state.fetch_done = True

    # 🏆 DISPLAY ADVANCED TABBED MERIT SYSTEM (UNSLOP DESIGN)
    if st.session_state.fetch_done and len(st.session_state.results_data) > 0:
        st.markdown("---")
        df = st.session_state.df
        
        # Prepare Overall CSV
        display_df = df[["Rank", "Course", "Seat No", "Name", "SGPA Str", "Marks", "Percentage Str", "Status"]].copy()
        display_df.columns = ["Rank", "Department", "Seat Number", "Student Name", "SGPA", "Marks", "Percentage", "Result Status"]
        csv_b64 = base64.b64encode(display_df.to_csv(index=False).encode('utf-8')).decode('utf-8')
        
        # Collect unique subjects across all students
        subject_map = {}
        for _, row in df.iterrows():
            subs = row.get("Subjects", [])
            if isinstance(subs, list):
                for s in subs:
                    key = s["short"]
                    if key not in subject_map:
                        subject_map[key] = {
                            "key": key,
                            "code": s["code"],
                            "type": s["type"],
                            "name": s["name"],
                            "rows": []
                        }
                    subject_map[key]["rows"].append({
                        "seat": str(row["Seat No"]),
                        "name": str(row["Name"]),
                        "dept": str(row["Course"]),
                        "marks": s["marks"],
                        "obtained": s["obtained"],
                        "max": s["max"],
                        "pct": s["pct"],
                        "grade": s["grade"],
                        "gp": s["gp"],
                        "cp": s["cp"],
                        "status": str(row["Status"]).upper()
                    })

        # Sort every subject's students by highest marks/percentage
        subject_list = []
        for k, sdata in subject_map.items():
            sdata["rows"].sort(key=lambda x: (x["pct"], x["obtained"]), reverse=True)
            for i, r in enumerate(sdata["rows"], 1):
                r["rank"] = i
            subject_list.append(sdata)

        # Prepare full JSON payload for interactive tabs + Vector PDF
        overall_payload = []
        for _, row in df.iterrows():
            overall_payload.append({
                "rank": int(row["Rank"]),
                "status": str(row["Status"]).upper(),
                "dept": str(row["Course"]),
                "seat": str(row["Seat No"]),
                "name": str(row["Name"]),
                "sgpa": str(row["SGPA Str"]),
                "marks": str(row["Marks"]),
                "perc": str(row["Percentage Str"]),
                "subjects": row["Subjects"] if isinstance(row["Subjects"], list) else []
            })

        # Quick Summary KPIs
        total_stu = len(overall_payload)
        passed_stu = sum(1 for r in overall_payload if "PASS" in r["status"])
        valid_sgpas = [float(r["sgpa"]) for r in overall_payload if r["sgpa"] not in ["N/A", ""]]
        top_sgpa = f"{max(valid_sgpas):.2f}" if valid_sgpas else "N/A"
        avg_sgpa = f"{(sum(valid_sgpas)/len(valid_sgpas)):.2f}" if valid_sgpas else "N/A"

        overall_json = json.dumps(overall_payload)
        subjects_json = json.dumps(subject_list)

        html_template = f"""<!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>MKBU NEP Merit System</title>
            <script src="https://cdn.tailwindcss.com"></script>
            <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap" rel="stylesheet">
            <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
            <script src="https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js"></script>
            <script src="https://cdnjs.cloudflare.com/ajax/libs/jspdf-autotable/3.8.2/jspdf.plugin.autotable.min.js"></script>
            <style>
                :root {{
                    --ink: #0f172a;
                    --muted: #64748b;
                    --line: #e2e8f0;
                    --surface: #ffffff;
                    --bg: #f8fafc;
                    --accent: #1d4ed8;
                }}
                body {{
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
                    background: var(--bg);
                    color: var(--ink);
                    -webkit-font-smoothing: antialiased;
                }}
                .font-mono-num {{ font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; }}
                .tab-btn {{
                    transition: all 0.15s ease;
                    border: 1px solid transparent;
                }}
                .tab-btn.active {{
                    background: var(--ink);
                    color: #ffffff;
                    border-color: var(--ink);
                }}
                .tab-btn:not(.active) {{
                    background: #ffffff;
                    color: #334155;
                    border-color: var(--line);
                }}
                .tab-btn:not(.active):hover {{
                    border-color: #94a3b8;
                    background: #f1f5f9;
                }}
                .no-scrollbar::-webkit-scrollbar {{ display: none; }}
                .no-scrollbar {{ -ms-overflow-style: none; scrollbar-width: none; }}
            </style>
        </head>
        <body class="p-2 sm:p-5">
            <div class="max-w-6xl mx-auto relative bg-white border border-slate-200 rounded-2xl overflow-hidden shadow-sm">
                
                <!-- SUBTLE WATERMARK LAYER -->
                <div style="position:absolute;inset:0;pointer-events:none;z-index:40;background-image:url(&quot;data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='420' height='420'%3E%3Ctext x='210' y='210' transform='rotate(-38,210,210)' text-anchor='middle' dominant-baseline='middle' font-size='32' font-family='Inter,sans-serif' font-weight='800' letter-spacing='3' fill='rgba(15,23,42,0.045)'%3EATOM ACADEMY%3C/text%3E%3C/svg%3E&quot;);background-repeat:repeat;"></div>

                <div class="relative z-10 p-4 sm:p-6">
                    <!-- UNSLOP EDITORIAL HEADER -->
                    <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-slate-200 pb-5 mb-5">
                        <div>
                            <div class="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500 mb-1.5">
                                <span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                                MKBU &middot; NEP SGPA Merit Report
                            </div>
                            <h1 class="text-xl sm:text-3xl font-extrabold tracking-tight text-slate-900">Final Merit Dashboard</h1>
                            <p class="text-xs sm:text-sm text-slate-500 mt-1">Ranked by SGPA &amp; Total Percentage with Subject-Wise Breakdown</p>
                        </div>
                        <div class="text-left sm:text-right shrink-0">
                            <div class="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">Published By</div>
                            <div class="text-sm font-extrabold tracking-tight text-slate-900">ATOM ACADEMY</div>
                        </div>
                    </div>

                    <!-- KPI STRIP -->
                    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5">
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Students</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-slate-900 font-mono-num mt-0.5">{total_stu}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Passed</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-emerald-700 font-mono-num mt-0.5">{passed_stu}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Top SGPA</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-blue-700 font-mono-num mt-0.5">{top_sgpa}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Avg SGPA</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-slate-900 font-mono-num mt-0.5">{avg_sgpa}</div>
                        </div>
                    </div>

                    <!-- TAB BAR (SUBJECT-WISE + INDIVIDUAL + OVERALL) -->
                    <div class="flex items-center gap-2 overflow-x-auto no-scrollbar pb-2 mb-4" id="tabBar"></div>

                    <!-- SEARCH & ACTION BAR -->
                    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                        <div class="relative flex-1 max-w-sm">
                            <i class="fas fa-search text-slate-400 text-xs absolute left-3 top-1/2 -translate-y-1/2"></i>
                            <input id="searchInput" type="text" oninput="renderActiveView()" placeholder="Search seat no or student name..." class="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg bg-white focus:outline-none focus:border-slate-900 transition">
                        </div>
                        <div class="flex flex-wrap gap-2">
                            <button onclick="generateActivePDF()" id="pdfTabBtn" class="bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-file-pdf"></i> Download Current PDF
                            </button>
                            <button onclick="generateAllPDF()" id="pdfAllBtn" class="bg-blue-700 hover:bg-blue-800 text-white text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-layer-group"></i> Full Report PDF
                            </button>
                            <button onclick="downloadCSV()" class="bg-white hover:bg-slate-50 text-slate-800 border border-slate-300 text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-file-csv text-emerald-600"></i> CSV
                            </button>
                        </div>
                    </div>

                    <!-- DYNAMIC VIEW CONTAINER -->
                    <div id="viewContainer" class="w-full overflow-x-auto border border-slate-200 rounded-xl bg-white"></div>

                    <!-- FOOTER -->
                    <div class="text-center text-[9px] sm:text-[10px] font-semibold text-slate-400 uppercase tracking-[0.14em] border-t border-slate-200 pt-4 mt-6">
                        &copy; ATOM ACADEMY | GENERATED VIA OFFICIAL PORTAL | DO NOT DISTRIBUTE WITHOUT PERMISSION
                    </div>
                </div>
            </div>

            <script>
                const overallData = {overall_json};
                const subjectsData = {subjects_json};
                const csvBase64 = "{csv_b64}";
                let activeTab = 'overall';

                function buildTabs() {{
                    const bar = document.getElementById('tabBar');
                    let html = `<button class="tab-btn px-3.5 py-1.5 rounded-lg text-[11px] font-bold whitespace-nowrap ${{activeTab === 'overall' ? 'active' : ''}}" onclick="switchTab('overall')">
                        <i class="fas fa-trophy mr-1"></i> Overall Sem Merit
                    </button>`;

                    subjectsData.forEach((sub, idx) => {{
                        const label = sub.type ? `${{sub.type}} (${{sub.code}})` : sub.code;
                        html += `<button class="tab-btn px-3 py-1.5 rounded-lg text-[11px] font-semibold whitespace-nowrap ${{activeTab === 'sub_' + idx ? 'active' : ''}}" onclick="switchTab('sub_${{idx}}')" title="${{sub.name}}">
                            ${{label}}
                        </button>`;
                    }});

                    html += `<button class="tab-btn px-3.5 py-1.5 rounded-lg text-[11px] font-bold whitespace-nowrap ${{activeTab === 'individual' ? 'active' : ''}}" onclick="switchTab('individual')">
                        <i class="fas fa-id-card mr-1"></i> Individual Cards
                    </button>`;

                    bar.innerHTML = html;
                }}

                function switchTab(tabId) {{
                    activeTab = tabId;
                    buildTabs();
                    renderActiveView();
                }}

                function statusPill(st) {{
                    const u = (st || '').toUpperCase();
                    if (u.includes('PASS')) return `<span class="px-2 py-0.5 rounded-full text-[9px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">${{u}}</span>`;
                    if (u.includes('FAIL') || u.includes('ATKT')) return `<span class="px-2 py-0.5 rounded-full text-[9px] font-bold bg-rose-50 text-rose-700 border border-rose-200">${{u}}</span>`;
                    return `<span class="px-2 py-0.5 rounded-full text-[9px] font-bold bg-amber-50 text-amber-700 border border-amber-200">${{u}}</span>`;
                }}

                function rankBadge(r) {{
                    if (r === 1) return `<span class="font-extrabold text-amber-600 font-mono-num">01</span>`;
                    if (r === 2) return `<span class="font-extrabold text-slate-500 font-mono-num">02</span>`;
                    if (r === 3) return `<span class="font-extrabold text-orange-600 font-mono-num">03</span>`;
                    return `<span class="font-semibold text-slate-500 font-mono-num">#${{r}}</span>`;
                }}

                function renderActiveView() {{
                    const q = (document.getElementById('searchInput').value || '').toLowerCase().trim();
                    const container = document.getElementById('viewContainer');

                    if (activeTab === 'overall') {{
                        const filtered = overallData.filter(r => r.name.toLowerCase().includes(q) || r.seat.toLowerCase().includes(q) || r.dept.toLowerCase().includes(q));
                        let rows = filtered.map(r => `
                            <tr class="hover:bg-slate-50 transition-colors border-b border-slate-100 last:border-0">
                                <td class="p-2.5 text-center text-xs whitespace-nowrap">${{rankBadge(r.rank)}}</td>
                                <td class="p-2.5 text-xs font-mono-num text-slate-500 whitespace-nowrap">${{r.seat}}</td>
                                <td class="p-2.5 text-xs font-semibold text-slate-900">${{r.name}}</td>
                                <td class="p-2.5 text-[10px] font-semibold text-slate-600 whitespace-nowrap">${{r.dept}}</td>
                                <td class="p-2.5 text-xs font-extrabold text-blue-700 font-mono-num text-center whitespace-nowrap">${{r.sgpa}}</td>
                                <td class="p-2.5 text-xs font-mono-num text-slate-700 text-center whitespace-nowrap">${{r.marks}}</td>
                                <td class="p-2.5 text-xs font-bold text-slate-900 font-mono-num text-center whitespace-nowrap">${{r.perc}}</td>
                                <td class="p-2.5 text-center whitespace-nowrap">${{statusPill(r.status)}}</td>
                            </tr>`).join('');
                        container.innerHTML = `
                            <table class="w-full text-left border-collapse">
                                <thead>
                                    <tr class="bg-slate-50 border-b border-slate-200 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                                        <th class="p-2.5 text-center">Rank</th>
                                        <th class="p-2.5">Seat No</th>
                                        <th class="p-2.5">Student Name</th>
                                        <th class="p-2.5">Dept</th>
                                        <th class="p-2.5 text-center">SGPA</th>
                                        <th class="p-2.5 text-center">Marks</th>
                                        <th class="p-2.5 text-center">%</th>
                                        <th class="p-2.5 text-center">Result</th>
                                    </tr>
                                </thead>
                                <tbody>${{rows || '<tr><td colspan="8" class="p-6 text-center text-xs text-slate-400">No matching students.</td></tr>'}}</tbody>
                            </table>`;
                    }} else if (activeTab.startsWith('sub_')) {{
                        const idx = parseInt(activeTab.replace('sub_', ''), 10);
                        const sub = subjectsData[idx];
                        const filtered = sub.rows.filter(r => r.name.toLowerCase().includes(q) || r.seat.toLowerCase().includes(q));
                        let rows = filtered.map(r => `
                            <tr class="hover:bg-slate-50 transition-colors border-b border-slate-100 last:border-0">
                                <td class="p-2.5 text-center text-xs whitespace-nowrap">${{rankBadge(r.rank)}}</td>
                                <td class="p-2.5 text-xs font-mono-num text-slate-500 whitespace-nowrap">${{r.seat}}</td>
                                <td class="p-2.5 text-xs font-semibold text-slate-900">${{r.name}}</td>
                                <td class="p-2.5 text-xs font-mono-num font-bold text-slate-800 text-center whitespace-nowrap">${{r.marks}}</td>
                                <td class="p-2.5 text-xs font-extrabold text-blue-700 font-mono-num text-center whitespace-nowrap">${{r.pct}}%</td>
                                <td class="p-2.5 text-xs font-bold text-slate-800 text-center whitespace-nowrap">${{r.grade}}</td>
                                <td class="p-2.5 text-xs font-mono-num text-slate-600 text-center whitespace-nowrap">${{r.gp}}</td>
                                <td class="p-2.5 text-xs font-mono-num text-slate-600 text-center whitespace-nowrap">${{r.cp}}</td>
                            </tr>`).join('');
                        container.innerHTML = `
                            <div class="p-3 sm:p-4 bg-slate-50/80 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                                <div>
                                    <span class="text-[10px] font-bold uppercase tracking-wider text-blue-700">${{sub.type}} &middot; Code ${{sub.code}}</span>
                                    <h2 class="text-xs sm:text-sm font-extrabold text-slate-900">${{sub.name}}</h2>
                                </div>
                                <span class="text-[10px] font-semibold text-slate-500">${{filtered.length}} Students Ranked</span>
                            </div>
                            <table class="w-full text-left border-collapse">
                                <thead>
                                    <tr class="bg-slate-50 border-b border-slate-200 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                                        <th class="p-2.5 text-center">Rank</th>
                                        <th class="p-2.5">Seat No</th>
                                        <th class="p-2.5">Student Name</th>
                                        <th class="p-2.5 text-center">Marks</th>
                                        <th class="p-2.5 text-center">%</th>
                                        <th class="p-2.5 text-center">Grade</th>
                                        <th class="p-2.5 text-center">GP</th>
                                        <th class="p-2.5 text-center">CP</th>
                                    </tr>
                                </thead>
                                <tbody>${{rows}}</tbody>
                            </table>`;
                    }} else {{
                        const filtered = overallData.filter(r => r.name.toLowerCase().includes(q) || r.seat.toLowerCase().includes(q));
                        let cards = filtered.map(r => {{
                            let subRows = (r.subjects || []).map(s => `
                                <tr class="border-b border-slate-100 last:border-0 text-[11px]">
                                    <td class="py-1.5 px-2 font-mono-num text-slate-500 whitespace-nowrap">${{s.code}}</td>
                                    <td class="py-1.5 px-2 font-medium text-slate-800">${{s.type}} - ${{s.name}}</td>
                                    <td class="py-1.5 px-2 text-center font-mono-num font-bold text-slate-800 whitespace-nowrap">${{s.marks}}</td>
                                    <td class="py-1.5 px-2 text-center font-mono-num text-blue-700 font-bold whitespace-nowrap">${{s.pct}}%</td>
                                    <td class="py-1.5 px-2 text-center font-bold whitespace-nowrap">${{s.grade}}</td>
                                </tr>`).join('');
                            return `
                            <div class="border border-slate-200 rounded-xl overflow-hidden bg-white">
                                <div class="p-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                                    <div>
                                        <div class="text-[10px] font-mono-num text-slate-500">Rank #${{r.rank}} &middot; Seat ${{r.seat}}</div>
                                        <div class="text-xs sm:text-sm font-extrabold text-slate-900">${{r.name}}</div>
                                    </div>
                                    <div class="flex items-center gap-3">
                                        <div class="text-right">
                                            <div class="text-[9px] uppercase font-bold text-slate-400">SGPA</div>
                                            <div class="text-sm font-extrabold text-blue-700 font-mono-num">${{r.sgpa}}</div>
                                        </div>
                                        <div class="text-right">
                                            <div class="text-[9px] uppercase font-bold text-slate-400">Total</div>
                                            <div class="text-xs font-bold text-slate-800 font-mono-num">${{r.marks}} (${{r.perc}})</div>
                                        </div>
                                        ${{statusPill(r.status)}}
                                    </div>
                                </div>
                                <div class="overflow-x-auto">
                                    <table class="w-full text-left border-collapse">
                                        <thead>
                                            <tr class="bg-white border-b border-slate-200 text-[9px] font-bold uppercase text-slate-400">
                                                <th class="py-1.5 px-2">Code</th>
                                                <th class="py-1.5 px-2">Subject</th>
                                                <th class="py-1.5 px-2 text-center">Marks</th>
                                                <th class="py-1.5 px-2 text-center">%</th>
                                                <th class="py-1.5 px-2 text-center">Grade</th>
                                            </tr>
                                        </thead>
                                        <tbody>${{subRows || '<tr><td colspan="5" class="p-3 text-center text-xs text-slate-400">No subject breakdown found.</td></tr>'}}</tbody>
                                    </table>
                                </div>
                            </div>`;
                        }}).join('');
                        container.innerHTML = `<div class="p-3 sm:p-4 grid grid-cols-1 gap-4 bg-slate-50/40">${{cards}}</div>`;
                    }}
                }}

                function downloadCSV() {{
                    const csvStr = atob(csvBase64);
                    const blob = new Blob([csvStr], {{ type: 'text/csv;charset=utf-8;' }});
                    const url = URL.createObjectURL(blob);
                    const link = document.createElement('a');
                    link.href = url;
                    link.setAttribute('download', 'MKBU_Merit_List.csv');
                    document.body.appendChild(link);
                    link.click();
                    document.body.removeChild(link);
                }}

                function decoratePages(doc) {{
                    const pageCount = doc.internal.getNumberOfPages();
                    for (let i = 1; i <= pageCount; i++) {{
                        doc.setPage(i);
                        doc.saveGraphicsState();
                        if (doc.GState) doc.setGState(new doc.GState({{ opacity: 0.06 }}));
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(34);
                        doc.setTextColor(15, 23, 42);
                        for (let y = 75; y <= 255; y += 90) {{
                            doc.text('ATOM ACADEMY', 65, y, {{ angle: 35, align: 'center' }});
                            doc.text('ATOM ACADEMY', 155, y + 35, {{ angle: 35, align: 'center' }});
                        }}
                        doc.restoreGraphicsState();
                        doc.setDrawColor(226, 232, 240);
                        doc.setLineWidth(0.35);
                        doc.line(10, 285, 200, 285);
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(6.8);
                        doc.setTextColor(100, 116, 139);
                        doc.text('© ATOM ACADEMY | GENERATED VIA OFFICIAL PORTAL | DO NOT DISTRIBUTE WITHOUT PERMISSION', 10, 290);
                        doc.text('Page ' + i + ' of ' + pageCount, 200, 290, {{ align: 'right' }});
                    }}
                }}

                function generateActivePDF() {{
                    const {{ jsPDF }} = window.jspdf;
                    const doc = new jsPDF({{ orientation: 'portrait', unit: 'mm', format: 'a4' }});
                    if (activeTab.startsWith('sub_')) {{
                        const sub = subjectsData[parseInt(activeTab.replace('sub_', ''), 10)];
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(13);
                        doc.text(`${{sub.type}} (${{sub.code}}) - Subject Merit List`, 10, 16);
                        doc.setFontSize(8.5);
                        doc.setTextColor(100, 116, 139);
                        doc.text(sub.name.slice(0, 95), 10, 22);
                        doc.autoTable({{
                            startY: 27,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'MARKS', '%', 'GRADE', 'GP', 'CP']],
                            body: sub.rows.map(r => [r.rank <= 3 ? String(r.rank) : '#' + r.rank, r.seat, r.name, r.marks, r.pct + '%', r.grade, r.gp, r.cp]),
                            theme: 'grid',
                            rowPageBreak: 'avoid',
                            headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                            styles: {{ fontSize: 7.5, cellPadding: 2.2, overflow: 'linebreak' }}
                        }});
                        decoratePages(doc);
                        doc.save(`MKBU_Subject_${{sub.code}}.pdf`);
                    }} else {{
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(14);
                        doc.text('FINAL OVERALL MERIT LIST (SGPA)', 10, 16);
                        doc.setFontSize(8.5);
                        doc.setTextColor(100, 116, 139);
                        doc.text('Sorted by SGPA & Total Percentage | ATOM ACADEMY', 10, 22);
                        doc.autoTable({{
                            startY: 27,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'DEPT', 'SGPA', 'MARKS', '%', 'RESULT']],
                            body: overallData.map(r => [r.rank <= 3 ? String(r.rank) : '#' + r.rank, r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status]),
                            theme: 'grid',
                            rowPageBreak: 'avoid',
                            headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                            styles: {{ fontSize: 7.5, cellPadding: 2.2, overflow: 'linebreak' }},
                            columnStyles: {{
                                0: {{ cellWidth: 12, halign: 'center' }},
                                1: {{ cellWidth: 20 }},
                                2: {{ cellWidth: 58, fontStyle: 'bold' }},
                                3: {{ cellWidth: 18, halign: 'center' }},
                                4: {{ cellWidth: 16, halign: 'center', fontStyle: 'bold', textColor: [29, 78, 216] }},
                                5: {{ cellWidth: 22, halign: 'center' }},
                                6: {{ cellWidth: 22, halign: 'center' }},
                                7: {{ cellWidth: 22, halign: 'center', fontSize: 7 }}
                            }}
                        }});
                        decoratePages(doc);
                        doc.save('MKBU_Overall_Merit_List.pdf');
                    }}
                }}

                function generateAllPDF() {{
                    const {{ jsPDF }} = window.jspdf;
                    const doc = new jsPDF({{ orientation: 'portrait', unit: 'mm', format: 'a4' }});
                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(14);
                    doc.text('MKBU COMPLETE MERIT REPORT (OVERALL + SUBJECT-WISE)', 10, 16);
                    doc.autoTable({{
                        startY: 22,
                        margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                        head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'DEPT', 'SGPA', 'MARKS', '%', 'RESULT']],
                        body: overallData.map(r => [r.rank <= 3 ? String(r.rank) : '#' + r.rank, r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status]),
                        theme: 'grid',
                        rowPageBreak: 'avoid',
                        headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                        styles: {{ fontSize: 7.5, cellPadding: 2, overflow: 'linebreak' }}
                    }});
                    subjectsData.forEach(sub => {{
                        doc.addPage();
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(12);
                        doc.setTextColor(15, 23, 42);
                        doc.text(`${{sub.type}} (${{sub.code}}) - Subject Ranking`, 10, 16);
                        doc.setFontSize(8);
                        doc.setTextColor(100, 116, 139);
                        doc.text(sub.name.slice(0, 100), 10, 21);
                        doc.autoTable({{
                            startY: 26,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'MARKS', '%', 'GRADE', 'GP', 'CP']],
                            body: sub.rows.map(r => [r.rank <= 3 ? String(r.rank) : '#' + r.rank, r.seat, r.name, r.marks, r.pct + '%', r.grade, r.gp, r.cp]),
                            theme: 'grid',
                            rowPageBreak: 'avoid',
                            headStyles: {{ fillColor: [29, 78, 216], fontSize: 7.5 }},
                            styles: {{ fontSize: 7.5, cellPadding: 2, overflow: 'linebreak' }}
                        }});
                    }});
                    decoratePages(doc);
                    doc.save('MKBU_Complete_Merit_Report.pdf');
                }}

                buildTabs();
                renderActiveView();
            </script>
        </body>
        </html>"""

        # Embed custom HTML directly inside Streamlit
        st.subheader("🏆 Your Advanced Merit Dashboard")
        components.html(html_template, height=1050, scrolling=True)
