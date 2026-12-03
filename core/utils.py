import re, os
def normalise_name(value):
    value=os.path.splitext(value)[0]
    value=re.sub(r"[^a-zA-Z0-9 ]"," ",value).lower()
    return " ".join(value.split())
def extract_pdf_text(uploaded_file):
    try:
        import fitz
        data=uploaded_file.read()
        uploaded_file.seek(0)
        doc=fitz.open(stream=data,filetype="pdf")
        return " ".join(page.get_text("text") for page in doc)[:30000]
    except Exception:
        try:
            uploaded_file.seek(0)
        except Exception: pass
        return ""
def find_student_match(filename,text,enrollments):
    source=normalise_name(filename+" "+text[:5000])
    matches=[]
    for enrollment in enrollments:
        name=normalise_name(enrollment.student.full_name)
        if name and name in source:
            matches.append(enrollment)
    return matches
