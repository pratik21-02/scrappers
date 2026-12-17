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

        # --- UNIVERSAL STREAM & SPECIALIZATION CATALOG (ALL FACULTIES) ---
        # Ordered from most specific specialization -> general department -> broad degree
        STREAM_CATALOG = [
            # Chemistry Specializations (M.Sc. / B.Sc.)
            ("Inorganic", [r"\binorganic\b"]),
            ("Organic", [r"\borganic\b"]),
            ("Analytical", [r"\banalytical\b"]),
            ("Physical", [r"\bphysical\s+chem", r"\bphysical\b"]),
            ("Industrial Chem", [r"\bindustrial\s+chem"]),
            ("Polymer", [r"\bpolymer\b"]),
            # Life Sciences & Core Sciences
            ("Microbiology", [r"\bmicrobiology\b", r"\bmim\d{3}\b", r"\bmic\d{3}\b"]),
            ("Biotechnology", [r"\bbiotechnology\b", r"\bbiotech\b", r"\bbtm\d{3}\b"]),
            ("Biochemistry", [r"\bbiochemistry\b", r"\bbcm\d{3}\b"]),
            ("Bioinformatics", [r"\bbioinformatics\b"]),
            ("Zoology", [r"\bzoology\b", r"\bzom\d{3}\b", r"\bzoo\d{3}\b"]),
            ("Botany", [r"\bbotany\b", r"\bbom\d{3}\b", r"\bbot\d{3}\b"]),
            ("Marine Science", [r"\bmarine\b"]),
            ("Environmental Sci", [r"\benvironmental\s+sci"]),
            ("Chemistry", [r"\bchemistry\b", r"\bchm\d{3}\b", r"\bche\d{3}\b"]),
            ("Physics", [r"\bphysics\b", r"\bphm\d{3}\b", r"\bphy\d{3}\b"]),
            ("Mathematics", [r"\bmathematics\b", r"\bmaths?\b", r"\bmam\d{3}\b", r"\bmat\d{3}\b"]),
            ("Statistics", [r"\bstatistics\b", r"\bstm\d{3}\b", r"\bsta\d{3}\b"]),
            ("Electronics", [r"\belectronics\b"]),
            ("Geology", [r"\bgeology\b"]),
            # IT & Computer Science
            ("Computer Science", [r"\bcomputer\s+sci", r"\bm\.?sc\.?\s*\(?it\)?", r"\bb\.?sc\.?\s*\(?it\)?", r"\bcsm\d{3}\b"]),
            ("BCA", [r"\bb\.?c\.?a\.?\b"]),
            ("MCA", [r"\bm\.?c\.?a\.?\b"]),
            # Commerce & Management
            ("Accountancy", [r"\baccountancy\b", r"\baccounting\b"]),
            ("Finance", [r"\bfinance\b"]),
            ("Marketing", [r"\bmarketing\b"]),
            ("HR Management", [r"\bhuman\s+resource\b"]),
            ("BBA", [r"\bb\.?b\.?a\.?\b"]),
            ("MBA", [r"\bm\.?b\.?a\.?\b"]),
            ("M.Com", [r"\bm\.?\s*com\b"]),
            ("B.Com", [r"\bb\.?\s*com\b", r"\bcommerce\b"]),
            # Arts & Humanities
            ("Psychology", [r"\bpsychology\b"]),
            ("Sociology", [r"\bsociology\b"]),
            ("Economics", [r"\beconomics\b"]),
            ("History", [r"\bhistory\b"]),
            ("Political Science", [r"\bpolitical\s+sci"]),
            ("Geography", [r"\bgeography\b"]),
            ("Philosophy", [r"\bphilosophy\b"]),
            ("English", [r"\benglish\s+lit", r"\benglish\b"]),
            ("Gujarati", [r"\bgujarati\b"]),
            ("Hindi", [r"\bhindi\b"]),
            ("Sanskrit", [r"\bsanskrit\b"]),
            ("Journalism", [r"\bjournalism\b", r"\bmass\s+comm"]),
            # Law & Education
            ("LL.B", [r"\bll\.?b\.?\b", r"\blaw\b"]),
            ("B.Ed", [r"\bb\.?\s*ed\.?\b", r"\beducation\b"]),
            # Broad Degree Fallbacks
            ("M.Sc", [r"\bm\.?\s*sc\.?\b"]),
            ("B.Sc", [r"\bb\.?\s*sc\.?\b"]),
            ("M.A", [r"\bm\.?\s*a\.?\b"]),
            ("B.A", [r"\bb\.?\s*a\.?\b"]),
        ]

        def detect_branch_label(text_chunk, ignore_broad=False):
            if not text_chunk:
                return None
            t = text_chunk.lower()
            broad_set = {"M.Sc", "B.Sc", "M.A", "B.A", "B.Com", "M.Com"}
            for label, patterns in STREAM_CATALOG:
                if ignore_broad and label in broad_set:
                    continue
                for pat in patterns:
                    if re.search(pat, t):
                        return label
            return None

        def detect_branch_from_marksheet(subjects_list, page_text, fallback_branch):
            """
            NASA-Level Live Marksheet Classifier:
            1. Prioritizes Major / Core subjects (ignores Minor, MDC, AEC, SEC, IKS)
               so a Zoology Major with Minor Chemistry is classified as Zoology!
            2. Checks all subjects if no Major/Core tag exists (e.g., CBCS M.Sc. Organic/Physical/Analytical).
            3. Falls back to PDF section branch if marksheet is empty/absent.
            """
            if subjects_list:
                # Step 1: Filter Major / Core / Specialization subjects first
                major_subs = [
                    s for s in subjects_list
                    if re.search(r'\bmajor\b|\bcore\b|\bdsc\b|\bspec', s.get("type", ""), re.IGNORECASE)
                ]
                target_subs = major_subs if major_subs else subjects_list

                # Tally votes across target subjects (so 4 Organic papers beat 1 generic paper)
                votes = {}
                for s in target_subs:
                    # Skip common skill/ability/multidisciplinary papers if mixed in
                    if not major_subs and re.search(r'\b(minor|mdc|aec|sec|iks|vac|fc|foundation|english\s+lang)\b', f"{s.get('type','')} {s.get('name','')}", re.IGNORECASE):
                        continue
                    blob = f"{s.get('code','')} {s.get('name','')}"
                    lbl = detect_branch_label(blob, ignore_broad=True)
                    if lbl:
                        votes[lbl] = votes.get(lbl, 0) + 1

                if votes:
                    # Pick the highest-voted specialization/stream
                    return max(votes.items(), key=lambda kv: kv[1])[0]

            # Step 2: Check Programme line in marksheet (if fallback is generic)
            prog_match = re.search(r'PROGRAMME[^:]*:\s*([^\n|]+)', page_text, re.IGNORECASE)
            if prog_match and fallback_branch in ("General", "Department", "B.Sc", "M.Sc", "B.A", "M.A", "B.Com", "M.Com"):
                prog_lbl = detect_branch_label(prog_match.group(1), ignore_broad=True)
                if prog_lbl:
                    return prog_lbl

            return fallback_branch

        # 1. READ PDFs AND EXTRACT SEAT NOS & SIDs
        with st.spinner("Extracting Data from PDFs..."):
            for file in uploaded_files:
                pdf_reader = PyPDF2.PdfReader(file)
                full_text = ""
                for page in pdf_reader.pages:
                    full_text += (page.extract_text() or "") + "\n"

                # Fallback course from filename / PDF header
                f_low = file.name.lower()
                default_course = detect_branch_label(f_low) or detect_branch_label(full_text[:1200])
                if not default_course:
                    clean_name = re.sub(r'[^a-zA-Z\s]', '', file.name.replace('.pdf', ''))
                    words = clean_name.split()
                    default_course = words[0].capitalize() if words else "General"

                # --- INLINE SECTION TRACKING EXTRACTION ---
                # Tracks subject headers like "22887-Physical Chemistry-III" inside multi-branch PDFs
                current_branch = default_course
                clean_lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
                branch_by_pos = []

                joined_stream = ""
                for ln in clean_lines:
                    if re.search(r'\b\d{4,5}\s*-\s*[A-Za-z]', ln):
                        detected = detect_branch_label(ln, ignore_broad=True)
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

                        # Extract Student Metadata (College, Programme, Exam Session)
                        def extract_meta(label_pattern):
                            lbl = soup.find(string=re.compile(label_pattern, re.IGNORECASE))
                            if lbl:
                                nxt = lbl.find_next('td')
                                if nxt:
                                    return " ".join(nxt.get_text(" ", strip=True).split())
                            return ""

                        college_name = extract_meta(r"College\s*:")
                        programme_name = extract_meta(r"Programme")
                        exam_session = extract_meta(r"Examination\s+Held")

                        # --- UNIFIED NEP + CBCS MARKSHEET PARSER ---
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

                        # 1. Extract SGPA & Result Status from page text
                        page_text = " ".join(soup.get_text(" ").split())
                        sgpa_match = re.search(r'SGPA\s*[:\-]?\s*(\d+(?:\.\d+)?)', page_text, re.IGNORECASE)
                        if sgpa_match:
                            sgpa_val = float(sgpa_match.group(1))
                            sgpa_str = f"{sgpa_val:.2f}"

                        res_match = re.search(r'RESULT\s*[:\-]?\s*(PASS|FAIL|ATKT|RESERVED[^\s,]*|WITHHELD|ABSENT|U\.?F\.?M\.?)', page_text, re.IGNORECASE)
                        if res_match:
                            result_status = res_match.group(1).upper().strip()

                        # 2. Extract Subject-Wise Rows (Works for BOTH NEP and CBCS tables!)
                        for tr in soup.find_all('tr'):
                            # Skip nested layout rows that contain sub-tables
                            if tr.find('table'):
                                continue
                            tds = [td.get_text(" ", strip=True) for td in tr.find_all(['td', 'th'])]
                            if not tds:
                                continue
                            row_upper = " ".join(tds).upper()

                            # Parse TOTAL row (NEP format)
                            if len(tds) >= 4 and (
                                tds[0].upper() == 'TOTAL'
                                or (len(tds) > 2 and tds[2].upper() == 'TOTAL')
                                or ('TOTAL' in row_upper and 'GRAND TOTAL' not in row_upper and 'RESULT' not in row_upper and 'SUBJECT' not in row_upper)
                            ):
                                pair_matches = re.findall(r'(\d+)\s*/\s*(\d+)', row_upper)
                                all_nums = re.findall(r'\b\d+\b', row_upper)
                                if pair_matches:
                                    total_max = int(pair_matches[-1][0])
                                    last_pair_str = f"{pair_matches[-1][0]}/{pair_matches[-1][1]}"
                                    idx_pair = row_upper.rfind(pair_matches[-1][0])
                                    after_pair = row_upper[idx_pair + len(pair_matches[-1][0]):]
                                    # Remove the "/min" part right after max
                                    after_pair = re.sub(r'^\s*/\s*\d+', '', after_pair)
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

                            # Parse Individual Subject Row (supports NEP + all CBCS layouts)
                            code_idx = -1
                            merged_code = None
                            merged_name = None

                            if re.match(r'^\d{4,6}$', tds[0]):
                                code_idx = 0
                            elif len(tds) > 1 and re.match(r'^\d{4,6}$', tds[1]):
                                code_idx = 1
                            else:
                                # Handle CBCS rows where code & subject name are in the same cell (e.g. "22881-Organic Chemistry-III")
                                for ci in (0, 1):
                                    if ci < len(tds):
                                        m_merged = re.match(r'^(\d{4,6})\s*[-–:]\s*(.+)$', tds[ci])
                                        if m_merged:
                                            code_idx = ci
                                            merged_code = m_merged.group(1)
                                            merged_name = m_merged.group(2).strip()
                                            break

                            if code_idx != -1 and len(tds) >= code_idx + 3:
                                if merged_code is not None:
                                    sub_code = merged_code
                                    sub_type = ""
                                    sub_name = merged_name
                                    numeric_cells = tds[code_idx + 1:]
                                else:
                                    sub_code = tds[code_idx]
                                    rest = tds[code_idx + 1:]

                                    # Detect whether NEP (has Subject Type like Major-I, Minor-I) or CBCS (Subject Name directly)
                                    if len(rest) >= 9 and re.match(r'^(Major|Minor|MDC|AEC|SEC|IKS|VAC|Core|Elective|DSC|DSE|GE|FC)', rest[0], re.IGNORECASE):
                                        sub_type = rest[0]
                                        sub_name = rest[1]
                                        numeric_cells = rest[2:]
                                    else:
                                        sub_type = ""
                                        sub_name = rest[0]
                                        numeric_cells = rest[1:]

                                # Skip header/garbage rows
                                if not sub_name or "SUBJECT NAME" in sub_name.upper() or "GRAND TOTAL" in sub_name.upper():
                                    continue

                                pair_matches = re.findall(r'(\d+)\s*/\s*(\d+)', " ".join(numeric_cells))
                                sub_max = int(pair_matches[-1][0]) if pair_matches else 0
                                sub_obt = 0
                                sub_pct = 0.0
                                sub_grade = "-"
                                sub_gp = "-"
                                sub_cp = "-"

                                # Case A: NEP format (credit, cce max/min, cce obt, see max/min, see obt, tot max/min, tot obt, %, grade, gp, cp)
                                if len(numeric_cells) >= 8 and re.match(r'^[A-FO][+\-]?$|^P$|^AB$', numeric_cells[-3].strip(), re.IGNORECASE):
                                    try:
                                        obt_m = re.findall(r'\d+', numeric_cells[-5])
                                        pct_m = re.findall(r'\d+(?:\.\d+)?', numeric_cells[-4])
                                        gp_m = re.findall(r'\d+', numeric_cells[-2])
                                        cp_m = re.findall(r'\d+', numeric_cells[-1])
                                        sub_obt = int(obt_m[0]) if obt_m else 0
                                        sub_pct = float(pct_m[0]) if pct_m else 0.0
                                        sub_grade = numeric_cells[-3].strip().upper()
                                        sub_gp = int(gp_m[0]) if gp_m else "-"
                                        sub_cp = int(cp_m[0]) if cp_m else "-"
                                    except Exception:
                                        pass
                                else:
                                    # Case B: CBCS / Percentage format
                                    # Check if last cell is a Grade/Status (PASS, FAIL, ATKT, AB, A+, etc.)
                                    last_cell = numeric_cells[-1].strip().upper() if numeric_cells else ""
                                    if re.match(r'^(PASS|FAIL|ATKT|AB|ABSENT|EXEMPT|[A-FO][+\-]?|P)$', last_cell):
                                        sub_grade = last_cell

                                    # Strategy 1: Inspect the LAST "a / b" pair in the row
                                    # - If a <= b (e.g. "81/100", "55/70", "70/70") -> CBCS "Obtained / Max" format!
                                    # - If a > b  (e.g. "100/40", "70/28")         -> "Max / Min" format, obtained is in the next cell.
                                    last_pair_idx = -1
                                    last_a, last_b = 0, 0
                                    for idx_nc, nc in enumerate(numeric_cells):
                                        p_nums = re.findall(r'(\d+)\s*/\s*(\d+)', nc)
                                        if p_nums:
                                            last_pair_idx = idx_nc
                                            last_a = int(p_nums[-1][0])
                                            last_b = int(p_nums[-1][1])

                                    found_obt = False
                                    if last_pair_idx != -1 and last_b > 0:
                                        if last_a <= last_b:
                                            # Direct CBCS "Obtained / Max" (e.g., 81 / 100, 55 / 70)
                                            sub_obt = last_a
                                            sub_max = last_b
                                            found_obt = True
                                        else:
                                            # "Max / Min" format (e.g., 70 / 28) -> look for Obtained in subsequent cells
                                            sub_max = last_a
                                            for next_nc in numeric_cells[last_pair_idx + 1:]:
                                                m_val = re.search(r'\b(\d+(?:\.\d+)?)\b', next_nc)
                                                if m_val and '/' not in next_nc:
                                                    cand = float(m_val.group(1))
                                                    if cand <= sub_max:
                                                        sub_obt = int(round(cand))
                                                        found_obt = True
                                                        break

                                    # Strategy 2: Fallback if no "a / b" pair exists in CBCS row
                                    if not found_obt:
                                        clean_nums = []
                                        for nc in numeric_cells:
                                            if '/' not in nc:
                                                m_num = re.match(r'^(\d+(?:\.\d+)?)\*?$', nc.strip())
                                                if m_num:
                                                    clean_nums.append(float(m_num.group(1)))
                                        if sub_max == 0 and len(clean_nums) >= 2:
                                            for c_max in (100, 80, 75, 70, 60, 50, 40, 30):
                                                if float(c_max) in clean_nums:
                                                    sub_max = c_max
                                                    break
                                        if clean_nums:
                                            if sub_max > 0:
                                                valid_scores = [int(round(x)) for x in clean_nums if x <= sub_max and int(round(x)) != sub_max]
                                                sub_obt = valid_scores[-1] if valid_scores else (sub_max if float(sub_max) in clean_nums else int(round(clean_nums[-1])))
                                            else:
                                                sub_obt = int(round(clean_nums[-1]))

                                    if sub_max > 0 and sub_obt >= 0:
                                        sub_pct = round((sub_obt / sub_max) * 100, 2)

                                if sub_max > 0 and sub_pct == 0.0 and sub_obt > 0:
                                    sub_pct = round((sub_obt / sub_max) * 100, 2)

                                subjects_list.append({
                                    "code": sub_code,
                                    "type": sub_type,
                                    "name": sub_name,
                                    "obtained": sub_obt,
                                    "max": sub_max,
                                    "marks": f"{sub_obt} / {sub_max}" if sub_max > 0 else (str(sub_obt) if sub_obt > 0 else "N/A"),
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

                        # Compute fallback if RESERVED/WITHHELD/ABSENT
                        if any(err in result_status.upper() for err in ["RESERVED", "U.ST", "ABSENT", "U.F.M", "WITHHELD"]):
                            sgpa_val = -1.0
                            sgpa_str = "N/A"
                            percentage_val = -1.0
                            percentage_str = "N/A"
                            marks_string = "N/A"

                        # --- LIVE MARKSHEET BRANCH INTELLIGENCE ---
                        # Auto-refines each student's branch using their actual Major/Core subjects!
                        smart_course = detect_branch_from_marksheet(subjects_list, page_text, course)

                        # ALWAYS capture a cleanly sanitized Official Marksheet Table (works for both CBCS & NEP)
                        raw_table_html = ""
                        marks_tbl = None
                        gt_cell = soup.find(lambda tag: tag.name in ['td', 'th'] and tag.text and "GRAND TOTAL" in tag.text.upper())
                        if gt_cell:
                            marks_tbl = gt_cell.find_parent('table')
                        if not marks_tbl:
                            candidate_tables = [
                                t for t in soup.find_all('table')
                                if not t.find('table') and any(k in t.get_text(" ").upper() for k in ("SUBJECT", "GRAND TOTAL", "PAPER", "MARKS", "SGPA"))
                            ]
                            if candidate_tables:
                                marks_tbl = max(candidate_tables, key=lambda t: len(t.find_all('tr')))
                        if marks_tbl:
                            tbl_copy = BeautifulSoup(str(marks_tbl), 'html.parser')
                            for bad in tbl_copy.find_all(['img', 'script', 'style', 'button', 'input']):
                                bad.decompose()
                            for tag in tbl_copy.find_all(True):
                                # Preserve colspan & rowspan so official headers align cleanly
                                keep_attrs = {}
                                if 'colspan' in tag.attrs:
                                    keep_attrs['colspan'] = tag.attrs['colspan']
                                if 'rowspan' in tag.attrs:
                                    keep_attrs['rowspan'] = tag.attrs['rowspan']
                                tag.attrs = keep_attrs
                            raw_table_html = str(tbl_copy)

                        results_data.append({
                            "Seat No": seat_no,
                            "Course": smart_course,
                            "Name": name,
                            "College": college_name,
                            "Programme": programme_name,
                            "Session": exam_session,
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

        # Detect whether this batch uses SGPA (NEP) or Percentage-only (CBCS)
        has_sgpa = bool((df["SGPA"] >= 0).any())

        # Prepare Overall CSV
        if has_sgpa:
            display_df = df[["Rank", "Course", "Seat No", "Name", "SGPA Str", "Marks", "Percentage Str", "Status"]].copy()
            display_df.columns = ["Rank", "Stream/Branch", "Seat Number", "Student Name", "SGPA", "Marks", "Percentage", "Result Status"]
        else:
            display_df = df[["Rank", "Course", "Seat No", "Name", "Marks", "Percentage Str", "Status"]].copy()
            display_df.columns = ["Rank", "Stream/Branch", "Seat Number", "Student Name", "Marks", "Percentage", "Result Status"]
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
                "college": str(row.get("College", "")),
                "programme": str(row.get("Programme", "")),
                "session": str(row.get("Session", "")),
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
        for s_name, rows in sorted(stream_map.items(), key=lambda kv: len(kv[1]), reverse=True):
            rows.sort(key=lambda x: (x["sgpa_num"], x["perc_num"]), reverse=True)
            for i, r in enumerate(rows, 1):
                r["branch_rank"] = i
            valid_s = [r["sgpa_num"] for r in rows if r["sgpa_num"] >= 0]
            valid_p = [r["perc_num"] for r in rows if r["perc_num"] > 0]
            passed_cnt = sum(1 for r in rows if "PASS" in r["status"])
            topper_name = rows[0]["name"] if rows else "-"
            streams_list.append({
                "name": s_name,
                "count": len(rows),
                "passed": passed_cnt,
                "pass_rate": f"{round((passed_cnt / len(rows)) * 100, 1)}%" if rows else "0%",
                "top_sgpa": f"{max(valid_s):.2f}" if valid_s else "N/A",
                "avg_sgpa": f"{(sum(valid_s)/len(valid_s)):.2f}" if valid_s else "N/A",
                "top_perc": f"{max(valid_p):.2f}%" if valid_p else "N/A",
                "avg_perc": f"{(sum(valid_p)/len(valid_p)):.2f}%" if valid_p else "N/A",
                "topper": topper_name,
                "rows": rows
            })

        # Quick Summary KPIs (Combined)
        total_stu = len(overall_payload)
        passed_stu = sum(1 for r in overall_payload if "PASS" in r["status"])
        valid_sgpas = [r["sgpa_num"] for r in overall_payload if r["sgpa_num"] >= 0]
        valid_percs = [r["perc_num"] for r in overall_payload if r["perc_num"] > 0]
        top_metric = f"{max(valid_sgpas):.2f}" if (has_sgpa and valid_sgpas) else (f"{max(valid_percs):.2f}%" if valid_percs else "N/A")
        avg_metric = f"{(sum(valid_sgpas)/len(valid_sgpas)):.2f}" if (has_sgpa and valid_sgpas) else (f"{(sum(valid_percs)/len(valid_percs)):.2f}%" if valid_percs else "N/A")
        metric_label_top = "Top SGPA" if has_sgpa else "Top Percentage"
        metric_label_avg = "Avg SGPA" if has_sgpa else "Avg Percentage"

        overall_json = json.dumps(overall_payload)
        streams_json = json.dumps(streams_list)
        has_sgpa_js = "true" if has_sgpa else "false"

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
                .filter-pill.active {{
                    background: #1d4ed8;
                    color: #ffffff;
                    border-color: #1d4ed8;
                }}
                .raw-fallback table {{
                    width: 100%;
                    border-collapse: collapse;
                    font-size: 11px;
                }}
                .raw-fallback th, .raw-fallback td {{
                    border: 1px solid #e2e8f0;
                    padding: 6px 8px;
                    text-align: left;
                }}
                .raw-fallback th {{
                    background: #f8fafc;
                    font-weight: 700;
                    color: #334155;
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
                                MKBU &middot; Smart Branch Intelligence Engine
                            </div>
                            <h1 class="text-xl sm:text-3xl font-extrabold tracking-tight text-slate-900">Final Merit Dashboard</h1>
                            <p class="text-xs sm:text-sm text-slate-500 mt-1">Auto-classified branch tabs, instant provisional marksheet viewer &amp; combined leaderboard</p>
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
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">{metric_label_top}</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-blue-700 font-mono-num mt-0.5" id="kpiTop">{top_metric}</div>
                        </div>
                        <div class="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                            <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500">{metric_label_avg}</div>
                            <div class="text-lg sm:text-2xl font-extrabold text-slate-900 font-mono-num mt-0.5" id="kpiAvg">{avg_metric}</div>
                        </div>
                    </div>

                    <!-- TAB BAR (BRANCH-WISE TABS + COMBINED TAB AT THE END) -->
                    <div class="flex items-center gap-2 overflow-x-auto no-scrollbar pb-2 mb-4" id="tabBar"></div>

                    <!-- SEARCH, STATUS FILTER & ACTION BAR -->
                    <div class="flex flex-col lg:flex-row lg:items-center justify-between gap-3 mb-4">
                        <div class="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 flex-1">
                            <div class="relative flex-1 max-w-xs">
                                <i class="fas fa-search text-slate-400 text-xs absolute left-3 top-1/2 -translate-y-1/2"></i>
                                <input id="searchInput" type="text" oninput="renderActiveView()" placeholder="Search seat no or student name..." class="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg bg-white focus:outline-none focus:border-slate-900 transition">
                            </div>
                            <div class="flex items-center gap-1.5" id="statusFilterBar">
                                <button onclick="setStatusFilter('ALL')" data-filter="ALL" class="filter-pill active px-2.5 py-1.5 rounded-lg text-[10px] font-bold border border-slate-200 bg-white text-slate-700 transition">All</button>
                                <button onclick="setStatusFilter('PASS')" data-filter="PASS" class="filter-pill px-2.5 py-1.5 rounded-lg text-[10px] font-bold border border-slate-200 bg-white text-slate-700 transition">Pass</button>
                                <button onclick="setStatusFilter('FAIL')" data-filter="FAIL" class="filter-pill px-2.5 py-1.5 rounded-lg text-[10px] font-bold border border-slate-200 bg-white text-slate-700 transition">Fail / ATKT</button>
                                <button onclick="setStatusFilter('OTHER')" data-filter="OTHER" class="filter-pill px-2.5 py-1.5 rounded-lg text-[10px] font-bold border border-slate-200 bg-white text-slate-700 transition">Other</button>
                            </div>
                        </div>
                        <div class="flex flex-wrap gap-2">
                            <button onclick="generateActivePDF()" id="pdfTabBtn" class="bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-file-pdf"></i> Current PDF
                            </button>
                            <button onclick="generateAllPDF()" id="pdfAllBtn" class="bg-blue-700 hover:bg-blue-800 text-white text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-layer-group"></i> Full Report PDF
                            </button>
                            <button onclick="downloadCSV()" class="bg-white hover:bg-slate-50 text-slate-800 border border-slate-300 text-[11px] font-bold px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition">
                                <i class="fas fa-file-csv text-emerald-600"></i> CSV
                            </button>
                        </div>
                    </div>

                    <!-- BRANCH COMPARISON STRIP (SHOWN IN COMBINED TAB WHEN MULTIPLE BRANCHES EXIST) -->
                    <div id="branchSummaryStrip" class="hidden grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-4"></div>

                    <!-- DYNAMIC VIEW CONTAINER -->
                    <div id="viewContainer" class="w-full overflow-x-auto border border-slate-200 rounded-xl bg-white"></div>

                    <!-- FOOTER -->
                    <div class="text-center text-[9px] sm:text-[10px] font-semibold text-slate-400 uppercase tracking-[0.14em] border-t border-slate-200 pt-4 mt-6">
                        &copy; ATOM ACADEMY | GENERATED VIA OFFICIAL PORTAL | DO NOT DISTRIBUTE WITHOUT PERMISSION
                    </div>
                </div>
            </div>

            <!-- CLEAN PROVISIONAL MARKSHEET MODAL -->
            <div id="marksheetModal" class="hidden fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-6" onclick="if(event.target.id==='marksheetModal') closeMarksheet()">
                <div class="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-3xl max-h-[90vh] flex flex-col overflow-hidden">
                    <div class="p-4 sm:p-5 bg-slate-50 border-b border-slate-200 flex items-start justify-between gap-3">
                        <div class="min-w-0">
                            <div class="flex items-center gap-2 flex-wrap">
                                <span class="px-2 py-0.5 rounded-md bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-bold uppercase tracking-wider" id="msDept">BRANCH</span>
                                <span class="text-[10px] font-semibold text-slate-400 uppercase tracking-wider" id="msSession"></span>
                            </div>
                            <h2 class="text-base sm:text-lg font-extrabold text-slate-900 mt-1 truncate" id="msName">Student Name</h2>
                            <div class="text-[11px] font-mono-num text-slate-500 mt-0.5" id="msMeta">Seat: - | Rank: -</div>
                            <div class="text-[10px] text-slate-400 mt-0.5 truncate" id="msCollege"></div>
                        </div>
                        <div class="flex items-center gap-2 shrink-0">
                            <button onclick="downloadStudentMarksheetPDF()" class="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-[10px] font-bold inline-flex items-center gap-1.5 transition">
                                <i class="fas fa-download"></i> Save PDF
                            </button>
                            <button onclick="closeMarksheet()" class="w-8 h-8 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-slate-500 hover:text-slate-900 flex items-center justify-center transition">
                                <i class="fas fa-times text-xs"></i>
                            </button>
                        </div>
                    </div>
                    <div class="p-4 sm:p-5 overflow-y-auto flex-1">
                        <div class="grid grid-cols-3 gap-3 mb-4">
                            <div class="border border-slate-200 rounded-xl p-2.5 bg-slate-50/70">
                                <div class="text-[9px] font-bold uppercase text-slate-400" id="msPrimaryLabel">SGPA</div>
                                <div class="text-base sm:text-lg font-extrabold text-blue-700 font-mono-num" id="msPrimaryVal">-</div>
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

                        <!-- VIEW MODE SWITCHER (STRUCTURED vs OFFICIAL MKBU TABLE) -->
                        <div id="msModeBar" class="hidden flex items-center justify-between gap-2 mb-3">
                            <span class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Marksheet View</span>
                            <div class="inline-flex rounded-lg border border-slate-200 p-0.5 bg-slate-50">
                                <button id="msBtnStructured" onclick="setMarksheetMode('structured')" class="px-2.5 py-1 rounded-md text-[10px] font-bold transition">Structured</button>
                                <button id="msBtnOfficial" onclick="setMarksheetMode('official')" class="px-2.5 py-1 rounded-md text-[10px] font-bold transition">Official Table</button>
                            </div>
                        </div>

                        <!-- STRUCTURED SUBJECT TABLE CONTAINER -->
                        <div id="msStructuredWrap" class="border border-slate-200 rounded-xl overflow-x-auto">
                            <table class="w-full text-left border-collapse">
                                <thead>
                                    <tr class="bg-slate-50 border-b border-slate-200 text-[9px] sm:text-[10px] font-bold uppercase tracking-wider text-slate-500">
                                        <th class="p-2.5">Code</th>
                                        <th class="p-2.5">Subject</th>
                                        <th class="p-2.5 text-center">Marks</th>
                                        <th class="p-2.5 text-center">%</th>
                                        <th class="p-2.5 text-center">Grade</th>
                                        <th class="p-2.5 text-center" id="msGpHead">GP</th>
                                        <th class="p-2.5 text-center" id="msCpHead">CP</th>
                                    </tr>
                                </thead>
                                <tbody id="msBody"></tbody>
                            </table>
                        </div>

                        <!-- CLEAN SANITIZED FALLBACK CONTAINER (OUTSIDE TABLE SO LAYOUT NEVER BREAKS) -->
                        <div id="msFallbackWrap" class="hidden border border-slate-200 rounded-xl p-3 overflow-x-auto raw-fallback bg-white"></div>
                    </div>
                </div>
            </div>

            <script>
                const overallData = {overall_json};
                const streamsData = {streams_json};
                const csvBase64 = "{csv_b64}";
                const hasSgpa = {has_sgpa_js};

                let activeTab = streamsData.length > 0 ? 'stream_0' : 'combined';
                let activeStatusFilter = 'ALL';
                let activeModalStudent = null;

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

                function setStatusFilter(f) {{
                    activeStatusFilter = f;
                    document.querySelectorAll('.filter-pill').forEach(btn => {{
                        btn.classList.toggle('active', btn.dataset.filter === f);
                    }});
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
                    activeModalStudent = stu;

                    document.getElementById('msDept').textContent = stu.dept;
                    document.getElementById('msSession').textContent = stu.session || stu.programme || '';
                    document.getElementById('msName').textContent = stu.name;
                    document.getElementById('msMeta').textContent = `Seat: ${{stu.seat}}  |  Overall Rank: #${{stu.rank}}`;
                    document.getElementById('msCollege').textContent = stu.college || '';

                    const stuHasSgpa = stu.sgpa && stu.sgpa !== 'N/A';
                    document.getElementById('msPrimaryLabel').textContent = stuHasSgpa ? 'SGPA' : 'Percentage';
                    document.getElementById('msPrimaryVal').textContent = stuHasSgpa ? stu.sgpa : stu.perc;
                    document.getElementById('msMarks').textContent = stuHasSgpa ? `${{stu.marks}} (${{stu.perc}})` : stu.marks;
                    document.getElementById('msStatus').innerHTML = statusPill(stu.status);

                    const body = document.getElementById('msBody');
                    const fallWrap = document.getElementById('msFallbackWrap');
                    const modeBar = document.getElementById('msModeBar');

                    const hasStructured = stu.subjects && stu.subjects.length > 0;
                    const hasOfficial = Boolean(stu.raw_html && stu.raw_html.trim().length > 0);

                    if (hasStructured) {{
                        const showGpCp = stu.subjects.some(s => s.gp !== '-' || s.cp !== '-');
                        document.getElementById('msGpHead').style.display = showGpCp ? '' : 'none';
                        document.getElementById('msCpHead').style.display = showGpCp ? '' : 'none';

                        body.innerHTML = stu.subjects.map(s => `
                            <tr class="border-b border-slate-100 last:border-0 text-[11px] hover:bg-slate-50">
                                <td class="p-2.5 font-mono-num text-slate-500 whitespace-nowrap">${{s.code}}</td>
                                <td class="p-2.5 font-medium text-slate-900">${{s.type ? `<span class="text-[9px] font-bold text-slate-400 uppercase mr-1">[${{s.type}}]</span>` : ''}}${{s.name}}</td>
                                <td class="p-2.5 text-center font-mono-num font-bold text-slate-800 whitespace-nowrap">${{s.marks}}</td>
                                <td class="p-2.5 text-center font-mono-num font-bold text-blue-700 whitespace-nowrap">${{s.pct > 0 ? s.pct + '%' : '-'}}</td>
                                <td class="p-2.5 text-center font-bold whitespace-nowrap">${{s.grade}}</td>
                                ${{showGpCp ? `<td class="p-2.5 text-center font-mono-num text-slate-600 whitespace-nowrap">${{s.gp}}</td><td class="p-2.5 text-center font-mono-num text-slate-600 whitespace-nowrap">${{s.cp}}</td>` : ''}}
                            </tr>`).join('');
                    }} else {{
                        body.innerHTML = `<tr><td colspan="7" class="p-6 text-center text-xs text-slate-400">Detailed subject breakdown was not returned by MKBU for this seat number.</td></tr>`;
                    }}

                    if (hasOfficial) {{
                        fallWrap.innerHTML = stu.raw_html;
                    }} else {{
                        fallWrap.innerHTML = `<div class="p-4 text-center text-xs text-slate-400">Official table not available.</div>`;
                    }}

                    // Show mode switcher when both views exist
                    if (hasStructured && hasOfficial) {{
                        modeBar.classList.remove('hidden');
                    }} else {{
                        modeBar.classList.add('hidden');
                    }}

                    // For percentage/CBCS students, default to Official Table if structured marks look incomplete; otherwise Structured
                    const structuredLooksValid = hasStructured && stu.subjects.some(s => s.obtained > 0 || s.max > 0);
                    if (!stuHasSgpa && hasOfficial && !structuredLooksValid) {{
                        setMarksheetMode('official');
                    }} else if (hasStructured) {{
                        setMarksheetMode('structured');
                    }} else if (hasOfficial) {{
                        setMarksheetMode('official');
                    }} else {{
                        setMarksheetMode('structured');
                    }}

                    document.getElementById('marksheetModal').classList.remove('hidden');
                }}

                function setMarksheetMode(mode) {{
                    const structWrap = document.getElementById('msStructuredWrap');
                    const fallWrap = document.getElementById('msFallbackWrap');
                    const btnS = document.getElementById('msBtnStructured');
                    const btnO = document.getElementById('msBtnOfficial');

                    if (mode === 'official') {{
                        structWrap.classList.add('hidden');
                        fallWrap.classList.remove('hidden');
                        btnO.className = 'px-2.5 py-1 rounded-md text-[10px] font-bold bg-slate-900 text-white transition';
                        btnS.className = 'px-2.5 py-1 rounded-md text-[10px] font-bold text-slate-600 hover:text-slate-900 transition';
                    }} else {{
                        structWrap.classList.remove('hidden');
                        fallWrap.classList.add('hidden');
                        btnS.className = 'px-2.5 py-1 rounded-md text-[10px] font-bold bg-slate-900 text-white transition';
                        btnO.className = 'px-2.5 py-1 rounded-md text-[10px] font-bold text-slate-600 hover:text-slate-900 transition';
                    }}
                }}

                function closeMarksheet() {{
                    document.getElementById('marksheetModal').classList.add('hidden');
                }}

                function downloadStudentMarksheetPDF() {{
                    if (!activeModalStudent) return;
                    const stu = activeModalStudent;
                    const {{ jsPDF }} = window.jspdf;
                    const doc = new jsPDF({{ orientation: 'portrait', unit: 'mm', format: 'a4' }});

                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(14);
                    doc.setTextColor(15, 23, 42);
                    doc.text('PROVISIONAL MARKSHEET SUMMARY', 10, 16);
                    doc.setFontSize(9);
                    doc.setTextColor(71, 85, 105);
                    doc.text(`Student: ${{stu.name}}`, 10, 23);
                    doc.text(`Seat No: ${{stu.seat}}   |   Branch: ${{stu.dept}}   |   Overall Rank: #${{stu.rank}}`, 10, 28);
                    doc.text(`Marks: ${{stu.marks}}   |   Percentage: ${{stu.perc}}   |   SGPA: ${{stu.sgpa}}   |   Result: ${{stu.status}}`, 10, 33);

                    const officialVisible = !document.getElementById('msFallbackWrap').classList.contains('hidden');
                    const officialTableEl = document.querySelector('#msFallbackWrap table');

                    if (officialVisible && officialTableEl) {{
                        doc.autoTable({{
                            html: officialTableEl,
                            startY: 39,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            theme: 'grid',
                            headStyles: {{ fillColor: [15, 23, 42], fontSize: 7 }},
                            styles: {{ fontSize: 7, cellPadding: 2, overflow: 'linebreak' }}
                        }});
                    }} else if (stu.subjects && stu.subjects.length > 0) {{
                        const showGpCp = stu.subjects.some(s => s.gp !== '-' || s.cp !== '-');
                        doc.autoTable({{
                            startY: 39,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: [showGpCp ? ['CODE', 'SUBJECT', 'MARKS', '%', 'GRADE', 'GP', 'CP'] : ['CODE', 'SUBJECT', 'MARKS', '%', 'STATUS/GRADE']],
                            body: stu.subjects.map(s => showGpCp
                                ? [s.code, (s.type ? `[${{s.type}}] ` : '') + s.name, s.marks, s.pct > 0 ? s.pct + '%' : '-', s.grade, String(s.gp), String(s.cp)]
                                : [s.code, (s.type ? `[${{s.type}}] ` : '') + s.name, s.marks, s.pct > 0 ? s.pct + '%' : '-', s.grade]
                            ),
                            theme: 'grid',
                            headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                            styles: {{ fontSize: 7.5, cellPadding: 2.2, overflow: 'linebreak' }}
                        }});
                    }} else if (officialTableEl) {{
                        doc.autoTable({{
                            html: officialTableEl,
                            startY: 39,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            theme: 'grid',
                            headStyles: {{ fillColor: [15, 23, 42], fontSize: 7 }},
                            styles: {{ fontSize: 7, cellPadding: 2, overflow: 'linebreak' }}
                        }});
                    }}
                    decoratePages(doc);
                    doc.save(`Marksheet_${{stu.seat}}_${{stu.name.replace(/\\s+/g, '_').slice(0, 20)}}.pdf`);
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
                    const summaryStrip = document.getElementById('branchSummaryStrip');

                    let dataRows = [];
                    let isCombined = (activeTab === 'combined');
                    let heading = 'Combined Merit List (All Streams)';

                    if (isCombined) {{
                        dataRows = overallData;
                        updateKPIs('{total_stu}', '{passed_stu}', '{top_metric}', '{avg_metric}');
                        if (streamsData.length > 1) {{
                            summaryStrip.classList.remove('hidden');
                            summaryStrip.innerHTML = streamsData.map((st, i) => `
                                <div onclick="switchTab('stream_${{i}}')" class="cursor-pointer border border-slate-200 hover:border-slate-900 rounded-xl p-3 bg-slate-50/70 transition">
                                    <div class="flex items-center justify-between">
                                        <span class="text-xs font-extrabold text-slate-900">${{st.name}}</span>
                                        <span class="text-[10px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 rounded-full">${{st.pass_rate}} Pass</span>
                                    </div>
                                    <div class="text-[10px] text-slate-500 mt-1 truncate">Topper: <strong class="text-slate-800">${{st.topper}}</strong></div>
                                    <div class="flex items-center justify-between text-[10px] font-mono-num text-slate-500 mt-1.5 pt-1.5 border-t border-slate-200/70">
                                        <span>${{st.count}} Students</span>
                                        <span class="font-bold text-blue-700">Top: ${{hasSgpa ? st.top_sgpa : st.top_perc}}</span>
                                    </div>
                                </div>`).join('');
                        }} else {{
                            summaryStrip.classList.add('hidden');
                        }}
                    }} else {{
                        summaryStrip.classList.add('hidden');
                        const idx = parseInt(activeTab.replace('stream_', ''), 10);
                        const st = streamsData[idx];
                        dataRows = st.rows;
                        heading = `${{st.name}} Branch Merit List`;
                        updateKPIs(st.count, st.passed, hasSgpa ? st.top_sgpa : st.top_perc, hasSgpa ? st.avg_sgpa : st.avg_perc);
                    }}

                    const filtered = dataRows.filter(r => {{
                        const matchesQuery = r.name.toLowerCase().includes(q) || r.seat.toLowerCase().includes(q) || r.dept.toLowerCase().includes(q);
                        if (!matchesQuery) return false;
                        const u = (r.status || '').toUpperCase();
                        if (activeStatusFilter === 'PASS') return u.includes('PASS');
                        if (activeStatusFilter === 'FAIL') return u.includes('FAIL') || u.includes('ATKT');
                        if (activeStatusFilter === 'OTHER') return !u.includes('PASS') && !u.includes('FAIL') && !u.includes('ATKT');
                        return true;
                    }});

                    const rowsHtml = filtered.map(r => `
                        <tr class="hover:bg-slate-50 transition-colors border-b border-slate-100 last:border-0">
                            <td class="p-2.5 text-center text-xs whitespace-nowrap">${{rankBadge(isCombined ? r.rank : r.branch_rank)}}</td>
                            <td class="p-2.5 text-xs font-mono-num text-slate-500 whitespace-nowrap">${{r.seat}}</td>
                            <td class="p-2.5 text-xs font-semibold text-slate-900">${{r.name}}</td>
                            <td class="p-2.5 text-[10px] font-semibold text-slate-600 whitespace-nowrap">${{r.dept}}</td>
                            ${{hasSgpa ? `<td class="p-2.5 text-xs font-extrabold text-blue-700 font-mono-num text-center whitespace-nowrap">${{r.sgpa}}</td>` : ''}}
                            <td class="p-2.5 text-xs font-mono-num text-slate-700 text-center whitespace-nowrap">${{r.marks}}</td>
                            <td class="p-2.5 text-xs font-bold ${{hasSgpa ? 'text-slate-900' : 'text-blue-700'}} font-mono-num text-center whitespace-nowrap">${{r.perc}}</td>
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
                                    ${{hasSgpa ? '<th class="p-2.5 text-center">SGPA</th>' : ''}}
                                    <th class="p-2.5 text-center">Marks</th>
                                    <th class="p-2.5 text-center">%</th>
                                    <th class="p-2.5 text-center">Result</th>
                                    <th class="p-2.5 text-center">Marksheet</th>
                                </tr>
                            </thead>
                            <tbody>${{rowsHtml || `<tr><td colspan="${{hasSgpa ? 9 : 8}}" class="p-6 text-center text-xs text-slate-400">No matching students.</td></tr>`}}</tbody>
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
                    doc.text(hasSgpa ? 'Sorted by SGPA & Total Percentage | ATOM ACADEMY' : 'Sorted by Highest Percentage | ATOM ACADEMY', 10, 22);

                    const headCols = hasSgpa
                        ? [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'SGPA', 'MARKS', '%', 'RESULT']]
                        : [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'MARKS', '%', 'RESULT']];

                    const bodyRows = rows.map(r => {{
                        const rk = isCombined ? r.rank : r.branch_rank;
                        const rkStr = rk <= 3 ? String(rk) : '#' + rk;
                        return hasSgpa
                            ? [rkStr, r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status]
                            : [rkStr, r.seat, r.name, r.dept, r.marks, r.perc, r.status];
                    }});

                    doc.autoTable({{
                        startY: 27,
                        margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                        head: headCols,
                        body: bodyRows,
                        theme: 'grid',
                        rowPageBreak: 'avoid',
                        headStyles: {{ fillColor: [15, 23, 42], fontSize: 7.5 }},
                        styles: {{ fontSize: 7.5, cellPadding: 2.2, overflow: 'linebreak' }}
                    }});
                    decoratePages(doc);
                    doc.save(filename);
                }}

                function generateAllPDF() {{
                    const {{ jsPDF }} = window.jspdf;
                    const doc = new jsPDF({{ orientation: 'portrait', unit: 'mm', format: 'a4' }});
                    const branchHead = hasSgpa
                        ? [['RANK', 'SEAT NO', 'STUDENT NAME', 'SGPA', 'MARKS', '%', 'RESULT']]
                        : [['RANK', 'SEAT NO', 'STUDENT NAME', 'MARKS', '%', 'RESULT']];

                    streamsData.forEach((st, idx) => {{
                        if (idx > 0) doc.addPage();
                        doc.setFont('helvetica', 'bold');
                        doc.setFontSize(13);
                        doc.setTextColor(15, 23, 42);
                        doc.text(`${{st.name.toUpperCase()}} BRANCH MERIT LIST`, 10, 16);
                        doc.setFontSize(8);
                        doc.setTextColor(100, 116, 139);
                        doc.text(`Students: ${{st.count}} | Pass Rate: ${{st.pass_rate}} | Top: ${{hasSgpa ? st.top_sgpa : st.top_perc}} | Avg: ${{hasSgpa ? st.avg_sgpa : st.avg_perc}}`, 10, 21);
                        doc.autoTable({{
                            startY: 26,
                            margin: {{ top: 15, bottom: 20, left: 10, right: 10 }},
                            head: branchHead,
                            body: st.rows.map(r => {{
                                const rk = r.branch_rank <= 3 ? String(r.branch_rank) : '#' + r.branch_rank;
                                return hasSgpa
                                    ? [rk, r.seat, r.name, r.sgpa, r.marks, r.perc, r.status]
                                    : [rk, r.seat, r.name, r.marks, r.perc, r.status];
                            }}),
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
                        head: hasSgpa
                            ? [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'SGPA', 'MARKS', '%', 'RESULT']]
                            : [['RANK', 'SEAT NO', 'STUDENT NAME', 'STREAM', 'MARKS', '%', 'RESULT']],
                        body: overallData.map(r => {{
                            const rk = r.rank <= 3 ? String(r.rank) : '#' + r.rank;
                            return hasSgpa
                                ? [rk, r.seat, r.name, r.dept, r.sgpa, r.marks, r.perc, r.status]
                                : [rk, r.seat, r.name, r.dept, r.marks, r.perc, r.status];
                        }}),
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
