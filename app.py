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
            def detect_branch_label(text_chunk):
                t = text_chunk.lower()
                if "inorganic" in t: return "Inorganic"
                if "organic" in t: return "Organic"
                if "analytical" in t: return "Analytical"
                if "physical" in t: return "Physical"
                if "biochemistry" in t: return "Biochemistry"
                if "microbiology" in t: return "Microbiology"
                if "biotechnology" in t: return "Biotechnology"
                if "botany" in t: return "Botany"
                if "zoology" in t: return "Zoology"
                if "chemistry" in t: return "Chemistry"
                if "physics" in t: return "Physics"
                if "math" in t: return "Mathematics"
                if "b.com" in t: return "B.Com"
                if "m.com" in t: return "M.Com"
                if "b.a" in t: return "B.A"
                if "m.a" in t: return "M.A"
                if "b.sc" in t: return "B.Sc"
                return None

            for file in uploaded_files:
                pdf_reader = PyPDF2.PdfReader(file)
                full_text = ""
                for page in pdf_reader.pages:
                    full_text += (page.extract_text() or "") + "\n"

                # Fallback course from filename / PDF header
                f_low = file.name.lower()
                default_course = detect_branch_label(f_low) or detect_branch_label(full_text[:1000])
                if not default_course:
                    clean_name = re.sub(r'[^a-zA-Z\s]', '', file.name.replace('.pdf', ''))
                    words = clean_name.split()
                    default_course = words[0].capitalize() if words else "General"

                # --- NASA-LEVEL INLINE SECTION TRACKING EXTRACTION ---
                # Tracks subject headers like "22887-Physical Chemistry-III" so a single PDF
                # with multiple branches assigns each student to their EXACT branch!
                current_branch = default_course
                clean_lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
                branch_by_pos = []

                joined_stream = ""
                for ln in clean_lines:
                    # Detect inline subject-header block (e.g., 22881-Organic..., 22887-Physical..., 22893-Analytical...)
                    if re.search(r'\b\d{5}\s*-\s*[A-Za-z]', ln):
                        detected = detect_branch_label(ln)
                        if detected:
                            current_branch = detected
                    branch_by_pos.append((len(joined_stream), current_branch))
                    joined_stream += ln + " "

                clean_text = re.sub(r'\s+', ' ', joined_stream)
                sid_matches = list(re.finditer(r'(?<!\d)\d{10,14}(?!\d)', clean_text))
                seat_matches = list(re.finditer(r'(?<!\d)\d{6,8}(?!\d)', clean_text))

                # SEQUENTIAL PAIRING LOGIC WITH EXACT BRANCH MAPPING
                sorted_sids = sorted(sid_matches, key=lambda x: x.start())
                sorted_seats = sorted(seat_matches, key=lambda x: x.start())

                min_len = min(len(sorted_sids), len(sorted_seats))
                for i in range(min_len):
                    sid = sorted_sids[i].group()
                    seat = sorted_seats[i].group()
                    seat_pos = sorted_seats[i].start()

                    # Find the active branch at this student's position in the PDF
                    stu_branch = default_course
                    for pos, b_name in branch_by_pos:
                        if pos <= seat_pos:
                            stu_branch = b_name
                        else:
                            break

                    if not any(s['sid'] == sid for s in extracted_students):
                        extracted_students.append({"seat": seat, "sid": sid, "course": stu_branch})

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

                        # Capture clean university HTML table as fallback for CBCS/percentage View modal
                        raw_table_html = ""
                        if not subjects_list:
                            result_tables = soup.find_all('table')
                            best_tbl = max(result_tables, key=lambda t: len(t.get_text(" ", strip=True)), default=None)
                            if best_tbl:
                                raw_table_html = str(best_tbl)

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
                            "Subjects": subjects_list,
                            "RawHTML": raw_table_html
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
        display_df.columns = ["Rank", "Stream/Branch", "Seat Number", "Student Name", "SGPA", "Marks", "Percentage", "Result Status"]
        csv_b64 = base64.b64encode(display_df.to_csv(index=False).encode('utf-8')).decode('utf-8')
        
        # Prepare full JSON payload for Combined + Stream/Branch-wise tabs
        overall_payload = []
        stream_map = {}

        for _, row in df.iterrows():
            entry = {
                "rank": int(row["Rank"]),
                "status": str(row["Status"]).upper(),
                "dept": str(row["Course"]),
                "seat": str(row["Seat No"]),
                "name": str(row["Name"]),
                "sgpa": str(row["SGPA Str"]),
                "sgpa_num": float(row["SGPA"]),
                "perc_num": float(row["Percentage"]),
                "marks": str(row["Marks"]),
                "perc": str(row["Percentage Str"]),
                "subjects": row["Subjects"] if isinstance(row["Subjects"], list) else [],
                "raw_html": str(row.get("RawHTML", ""))
            }
            overall_payload.append(entry)

            stream_name = entry["dept"]
            if stream_name not in stream_map:
                stream_map[stream_name] = []
            stream_map[stream_name].append(dict(entry))

        # Sort and assign independent branch ranks
        streams_list = []
        for s_name, rows in stream_map.items():
            rows.sort(key=lambda x: (x["sgpa_num"], x["perc_num"]), reverse=True)
            for i, r in enumerate(rows, 1):
                r["branch_rank"] = i
            valid_s = [r["sgpa_num"] for r in rows if r["sgpa_num"] >= 0]
            streams_list.append({
                "name": s_name,
                "count": len(rows),
                "passed": sum(1 for r in rows if "PASS" in r["status"]),
                "top_sgpa": f"{max(valid_s):.2f}" if valid_s else "N/A",
                "avg_sgpa": f"{(sum(valid_s)/len(valid_s)):.2f}" if valid_s else "N/A",
                "rows": rows
            })

        # Quick Summary KPIs (Combined)
        total_stu = len(overall_payload)
        passed_stu = sum(1 for r in overall_payload if "PASS" in r["status"])
        valid_sgpas = [float(r["sgpa"]) for r in overall_payload if r["sgpa"] not in ["N/A", ""]]
        top_sgpa = f"{max(valid_sgpas):.2f}" if valid_sgpas else "N/A"
        avg_sgpa = f"{(sum(valid_sgpas)/len(valid_sgpas)):.2f}" if valid_sgpas else "N/A"

        overall_json = json.dumps(overall_payload)
        streams_json = json.dumps(streams_list)

        html_template = f"""<!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>MKBU Stream-Wise Merit System</title>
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
                <div style="position:absolute;inset:0;pointer-events:none;z-index:20;background-image:url(&quot;data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='420' height='420'%3E%3Ctext x='210' y='210' transform='rotate(-38,210,210)' text-anchor='middle' dominant-baseline='middle' font-size='32' font-family='Inter,sans-serif' font-weight='800' letter-spacing='3' fill='rgba(15,23,42,0.045)'%3EATOM ACADEMY%3C/text%3E%3C/svg%3E&quot;);background-repeat:repeat;"></div>

                <div class="relative z-10 p-4 sm:p-6">
                    <!-- UNSLOP EDITORIAL HEADER -->
                    <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-slate-200 pb-5 mb-5">
                        <div>
                            <div class="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500 mb-1.5">
                                <span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                                MKBU &middot; Branch &amp; Stream Merit System
                            </div>
                            <h1 class="text-xl sm:text-3xl font-extrabold tracking-tight text-slate-900">Final Merit Dashboard</h1>
                            <p class="text-xs sm:text-sm text-slate-500 mt-1">Stream-wise rankings with instant marksheet preview &amp; combined merit list</p>
                        </div>
                        <div class="text-left sm:text-right shrink-0">
                            <div class="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">Published By</div>
                            <div class="text-sm font-extrabold tracking-tight text-slate-900">ATOM ACADEMY</div>
                        </div>
                    </div>

                    <!-- DYNAMIC KPI STRIP -->
                    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5" id="kpiStrip">
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Students</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-slate-900 font-mono-num mt-0.5" id="kpiTotal">{total_stu}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Passed</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-emerald-700 font-mono-num mt-0.5" id="kpiPassed">{passed_stu}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Top SGPA</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-blue-700 font-mono-num mt-0.5" id="kpiTop">{top_sgpa}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Avg SGPA</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-slate-900 font-mono-num mt-0.5" id="kpiAvg">{avg_sgpa}</div>
                        </div>
                    </div>

                    <!-- TAB BAR (BRANCH-WISE TABS + COMBINED TAB AT THE END) -->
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

            <!-- MARKSHEET MODAL (VIEW BUTTON) -->
            <div id="marksheetModal" class="hidden fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-6" onclick="if(event.target.id==='marksheetModal') closeMarksheet()">
                <div class="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-3xl max-h-[88vh] flex flex-col overflow-hidden">
                    <div class="p-4 sm:p-5 bg-slate-50 border-b border-slate-200 flex items-start justify-between gap-3">
                        <div>
                            <div class="text-[10px] font-bold uppercase tracking-widest text-blue-700" id="msDept">BRANCH</div>
                            <h2 class="text-base sm:text-lg font-extrabold text-slate-900 mt-0.5" id="msName">Student Name</h2>
                            <div class="text-[11px] font-mono-num text-slate-500 mt-0.5" id="msMeta">Seat: - | Rank: -</div>
                        </div>
                        <button onclick="closeMarksheet()" class="w-8 h-8 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-slate-500 hover:text-slate-900 flex items-center justify-center transition">
                            <i class="fas fa-times text-xs"></i>
                        </button>
                    </div>
                    <div class="p-4 sm:p-5 overflow-y-auto flex-1">
                        <div class="grid grid-cols-3 gap-3 mb-4">
                            <div class="border border-slate-200 rounded-xl p-2.5 bg-slate-50/70">
                                <div class="text-[9px] font-bold uppercase text-slate-400">SGPA</div>
                                <div class="text-base sm:text-lg font-extrabold text-blue-700 font-mono-num" id="msSgpa">-</div>
                            </div>
                            <div class="border border-slate-200 rounded-xl p-2.5 bg-slate-50/70">
                                <div class="text-[9px] font-bold uppercase text-slate-400">Total Marks</div>
                                <div class="text-sm sm:text-base font-extrabold text-slate-900 font-mono-num" id="msMarks">-</div>
                            </div>
                            <div class="border border-slate-200 rounded-xl p-2.5 bg-slate-50/70">
                                <div class="text-[9px] font-bold uppercase text-slate-400">Result</div>
                                <div class="mt-0.5" id="msStatus">-</div>
                            </div>
                        </div>
                        <div class="border border-slate-200 rounded-xl overflow-x-auto">
                            <table class="w-full text-left border-collapse">
                                <thead>
                                    <tr class="bg-slate-50 border-b border-slate-200 text-[9px] sm:text-[10px] font-bold uppercase tracking-wider text-slate-500">
                                        <th class="p-2.5">Code</th>
                                        <th class="p-2.5">Subject</th>
                                        <th class="p-2.5 text-center">Marks</th>
                                        <th class="p-2.5 text-center">%</th>
                                        <th class="p-2.5 text-center">Grade</th>
                                        <th class="p-2.5 text-center">GP</th>
                                        <th class="p-2.5 text-center">CP</th>
                                    </tr>
                                </thead>
                                <tbody id="msBody"></tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>

            <script>
                const overallData = {overall_json};
                const streamsData = {streams_json};
                const csvBase64 = "{csv_b64}";
                // Default to first branch tab if available, otherwise combined
                let activeTab = streamsData.length > 0 ? 'stream_0' : 'combined';

                function buildTabs() {{
                    const bar = document.getElementById('tabBar');
                    let html = '';

                    streamsData.forEach((st, idx) => {{
                        html += `<button class="tab-btn px-3.5 py-1.5 rounded-lg text-[11px] font-bold whitespace-nowrap ${{activeTab === 'stream_' + idx ? 'active' : ''}}" onclick="switchTab('stream_${{idx}}')">
                            ${{st.name}} <span class="opacity-60 font-mono-num ml-1">(${{st.count}})</span>
                        </button>`;
                    }});

                    html += `<button class="tab-btn px-3.5 py-1.5 rounded-lg text-[11px] font-bold whitespace-nowrap ${{activeTab === 'combined' ? 'active' : ''}}" onclick="switchTab('combined')">
                        <i class="fas fa-layer-group mr-1"></i> Combined All (${{overallData.length}})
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

                function openMarksheet(seatNo) {{
                    const stu = overallData.find(s => s.seat === seatNo);
                    if (!stu) return;
                    document.getElementById('msDept').textContent = stu.dept;
                    document.getElementById('msName').textContent = stu.name;
                    document.getElementById('msMeta').textContent = `Seat: ${{stu.seat}}  |  Overall Rank: #${{stu.rank}}`;
                    document.getElementById('msSgpa').textContent = stu.sgpa;
                    document.getElementById('msMarks').textContent = `${{stu.marks}} (${{stu.perc}})`;
                    document.getElementById('msStatus').innerHTML = statusPill(stu.status);

                    const body = document.getElementById('msBody');
                    if (stu.subjects && stu.subjects.length > 0) {{
                        body.innerHTML = stu.subjects.map(s => `
                            <tr class="border-b border-slate-100 last:border-0 text-[11px] hover:bg-slate-50">
                                <td class="p-2.5 font-mono-num text-slate-500 whitespace-nowrap">${{s.code}}</td>
                                <td class="p-2.5 font-medium text-slate-900">${{s.type ? s.type + ' - ' : ''}}${{s.name}}</td>
                                <td class="p-2.5 text-center font-mono-num font-bold text-slate-800 whitespace-nowrap">${{s.marks}}</td>
                                <td class="p-2.5 text-center font-mono-num font-bold text-blue-700 whitespace-nowrap">${{s.pct}}%</td>
                                <td class="p-2.5 text-center font-bold whitespace-nowrap">${{s.grade}}</td>
                                <td class="p-2.5 text-center font-mono-num text-slate-600 whitespace-nowrap">${{s.gp}}</td>
                                <td class="p-2.5 text-center font-mono-num text-slate-600 whitespace-nowrap">${{s.cp}}</td>
                            </tr>`).join('');
                    }} else if (stu.raw_html) {{
                        body.innerHTML = `<tr><td colspan="7" class="p-3 overflow-x-auto text-[10px] [&_table]:w-full [&_table]:border-collapse [&_td]:border [&_td]:border-slate-200 [&_td]:p-1.5 [&_th]:border [&_th]:border-slate-200 [&_th]:p-1.5 [&_th]:bg-slate-50">${{stu.raw_html}}</td></tr>`;
                    }} else {{
                        body.innerHTML = `<tr><td colspan="7" class="p-6 text-center text-xs text-slate-400">Detailed subject breakdown not available for this marksheet.</td></tr>`;
                    }}
                    document.getElementById('marksheetModal').classList.remove('hidden');
                }}

                function closeMarksheet() {{
                    document.getElementById('marksheetModal').classList.add('hidden');
                }}

                function updateKPIs(total, passed, top, avg) {{
                    document.getElementById('kpiTotal').textContent = total;
                    document.getElementById('kpiPassed').textContent = passed;
                    document.getElementById('kpiTop').textContent = top;
                    document.getElementById('kpiAvg').textContent = avg;
                }}

                function renderActiveView() {{
                    const q = (document.getElementById('searchInput').value || '').toLowerCase().trim();
                    const container = document.getElementById('viewContainer');

                    let dataRows = [];
                    let isCombined = (activeTab === 'combined');
                    let heading = 'Combined Merit List (All Streams)';

                    if (isCombined) {{
                        dataRows = overallData;
                        updateKPIs('{total_stu}', '{passed_stu}', '{top_sgpa}', '{avg_sgpa}');
                    }} else {{
                        const idx = parseInt(activeTab.replace('stream_', ''), 10);
                        const st = streamsData[idx];
                        dataRows = st.rows;
                        heading = `${{st.name}} Branch Merit List`;
                        updateKPIs(st.count, st.passed, st.top_sgpa, st.avg_sgpa);
                    }}

                    const filtered = dataRows.filter(r =>
                        r.name.toLowerCase().includes(q) ||
                        r.seat.toLowerCase().includes(q) ||
                        r.dept.toLowerCase().includes(q)
                    );

                    const rowsHtml = filtered.map(r => `
                        <tr class="hover:bg-slate-50 transition-colors border-b border-slate-100 last:border-0">
                            <td class="p-2.5 text-center text-xs whitespace-nowrap">${{rankBadge(isCombined ? r.rank : r.branch_rank)}}</td>
                            <td class="p-2.5 text-xs font-mono-num text-slate-500 whitespace-nowrap">${{r.seat}}</td>
                            <td class="p-2.5 text-xs font-semibold text-slate-900">${{r.name}}</td>
                            <td class="p-2.5 text-[10px] font-semibold text-slate-600 whitespace-nowrap">${{r.dept}}</td>
                            <td class="p-2.5 text-xs font-extrabold text-blue-700 font-mono-num text-center whitespace-nowrap">${{r.sgpa}}</td>
                            <td class="p-2.5 text-xs font-mono-num text-slate-700 text-center whitespace-nowrap">${{r.marks}}</td>
                            <td class="p-2.5 text-xs font-bold text-slate-900 font-mono-num text-center whitespace-nowrap">${{r.perc}}</td>
                            <td class="p-2.5 text-center whitespace-nowrap">${{statusPill(r.status)}}</td>
                            <td class="p-2.5 text-center whitespace-nowrap">
                                <button onclick="openMarksheet('${{r.seat}}')" class="px-2.5 py-1 rounded-md border border-slate-200 bg-white hover:bg-slate-900 hover:text-white hover:border-slate-900 text-[10px] font-bold text-slate-700 transition inline-flex items-center gap-1">
                                    <i class="fas fa-eye text-[9px]"></i> View
                                </button>
                            </td>
                        </tr>`).join('');

                    container.innerHTML = `
                        <div class="px-4 py-3 bg-slate-50/80 border-b border-slate-200 flex items-center justify-between gap-2">
                            <span class="text-xs font-extrabold text-slate-900">${{heading}}</span>
                            <span class="text-[10px] font-semibold text-slate-500">${{filtered.length}} Students</span>
                        </div>
                        <table class="w-full text-left border-collapse">
                            <thead>
                                <tr class="bg-slate-50 border-b border-slate-200 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                                    <th class="p-2.5 text-center">Rank</th>
                                    <th class="p-2.5">Seat No</th>
                                    <th class="p-2.5">Student Name</th>
                                    <th class="p-2.5">Stream</th>
                                    <th class="p-2.5 text-center">SGPA</th>
                                    <th class="p-2.5 text-center">Marks</th>
                                    <th class="p-2.5 text-center">%</th>
                                    <th class="p-2.5 text-center">Result</th>
                                    <th class="p-2.5 text-center">Marksheet</th>
                                </tr>
                            </thead>
                            <tbody>${{rowsHtml || '<tr><td colspan="9" class="p-6 text-center text-xs text-slate-400">No matching students.</td></tr>'}}</tbody>
                        </table>`;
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
                    const isCombined = (activeTab === 'combined');
                    let title = 'COMBINED MERIT LIST (ALL STREAMS)';
                    let rows = overallData;
                    let filename = 'MKBU_Combined_Merit_List.pdf';

                    if (!isCombined) {{
                        const st = streamsData[parseInt(activeTab.replace('stream_', ''), 10)];
                        title = `${{st.name.toUpperCase()}} BRANCH MERIT LIST`;
                        rows = st.rows;
                        filename = `MKBU_${{st.name}}_Merit_List.pdf`;
                    }}

                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(14);
                    doc.text(title, 10, 16);
                    doc.setFontSize(8.5);
                    doc.setTextColor(100, 116, 139);
                    doc.text('Sorted by SGPA & Total Percentage | ATOM ACADEMY', 10, 22);
                    doc.autoTable({{
                        startY: 27,
                        margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                        head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'SGPA', 'MARKS', '%', 'RESULT']],
                        body: rows.map(r => [
                            (isCombined ? r.rank : r.branch_rank) <= 3 ? String(isCombined ? r.rank : r.branch_rank) : '#' + (isCombined ? r.rank : r.branch_rank),
                            r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status
                        ]),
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
                    doc.save(filename);
                }}

                function generateAllPDF() {{
                    const {{ jsPDF }} = window.jspdf;
                    const doc = new jsPDF({{ orientation: 'portrait', unit: 'mm', format: 'a4' }});
                    streamsData.forEach((st, idx) => {{
                        if (idx > 0) doc.addPage();
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(13);
                        doc.setTextColor(15, 23, 42);
                        doc.text(`${{st.name.toUpperCase()}} BRANCH MERIT LIST`, 10, 16);
                        doc.setFontSize(8);
                        doc.setTextColor(100, 116, 139);
                        doc.text(`Students: ${{st.count}} | Top SGPA: ${{st.top_sgpa}} | Avg SGPA: ${{st.avg_sgpa}}`, 10, 21);
                        doc.autoTable({{
                            startY: 26,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'SGPA', 'MARKS', '%', 'RESULT']],
                            body: st.rows.map(r => [r.branch_rank <= 3 ? String(r.branch_rank) : '#' + r.branch_rank, r.seat, r.name, r.sgpa, r.marks, r.perc, r.status]),
                            theme: 'grid',
                            rowPageBreak: 'avoid',
                            headStyles: {{ fillColor: [29, 78, 216], fontSize: 7.5 }},
                            styles: {{ fontSize: 7.5, cellPadding: 2.2, overflow: 'linebreak' }}
                        }});
                    }});
                    if (streamsData.length > 0) doc.addPage();
                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(13);
                    doc.setTextColor(15, 23, 42);
                    doc.text('COMBINED MERIT LIST (ALL STREAMS)', 10, 16);
                    doc.autoTable({{
                        startY: 22,
                        margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                        head: [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'SGPA', 'MARKS', '%', 'RESULT']],
                        body: overallData.map(r => [r.rank <= 3 ? String(r.rank) : '#' + r.rank, r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status]),
                        theme: 'grid',
                        rowPageBreak: 'avoid',
                        headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                        styles: {{ fontSize: 7.5, cellPadding: 2, overflow: 'linebreak' }}
                    }});
                    decoratePages(doc);
                    doc.save('MKBU_Complete_Branch_Merit_Report.pdf');
                }}

                buildTabs();
                renderActiveView();
            </script>
        </body>
        </html>"""

        # Embed custom HTML directly inside Streamlit
        st.subheader("🏆 Your Advanced Branch-Wise Merit Dashboard")
        components.html(html_template, height=1050, scrolling=True)
