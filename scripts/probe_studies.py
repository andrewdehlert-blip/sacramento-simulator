"""Read public City traffic studies and keep only the lines and pages that mention people on foot. The documents themselves are not saved in the project."""
import io, pathlib, re, subprocess, sys
sys.path.insert(0, "scripts")
from common import S, log
B = "https://www.cityofsacramento.gov/content/dam/portal/cdd/Planning/Environmental-Impact-Reports/"
U = dict(convention_center=B + "Convention-Center/SCC-DEIR-Nov-2017.pdf", yamanee=B + "09_Appendix_H---Traffic-Impact-Study.pdf", broadway_bridge=B + "Broadway-Bridge/Broadway_Bridge_DEIR-EA_App_L_TransportationReport.pdf",
         old_sacramento="https://parks.ca.gov/pages/21299/files/osshp_gp_appendices_dec_2013.pdf", intermodal=B + "10_SITF_Traffic_Report.pdf")
out = pathlib.Path("/tmp/text"); out.mkdir()
for p in ("https://www.cityofsacramento.gov/robots.txt", "https://www.cityofsacramento.gov/community-development/planning/environmental/impact-reports"):
    try:
        r = S.get(p, timeout=60); log(p, r.status_code, len(r.text)); (out / (re.sub(r"\W+", "_", p)[-40:] + ".txt")).write_text(r.text if "robots" in p else "\n".join(sorted(set(re.findall(r'href="([^"]+)"', r.text)))))
    except Exception as e: log(p, type(e).__name__)
for k, u in U.items():
    try:
        r = S.get(u, timeout=180); r.raise_for_status(); pathlib.Path("/tmp/x.pdf").write_bytes(r.content)
        subprocess.run(["pdftotext", "-layout", "/tmp/x.pdf", "/tmp/x.txt"], check=True); pages = pathlib.Path("/tmp/x.txt").read_text(errors="replace").split("\f")
        keep = [f"=== {k} page {i + 1}\n{t}" for i, t in enumerate(pages) if re.search(r"pedestrian volum|peds?[ /(.#]|pedestrian count|Pedestrians", t, re.I)]
        (out / f"{k}.txt").write_text("\n".join(keep)); log(k, len(r.content) // 1000, "kB", len(pages), "pages,", len(keep), "kept")
    except Exception as e: log(k, type(e).__name__, str(e)[:150])
