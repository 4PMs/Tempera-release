"""OFFLINE ANALYSIS ONLY. Not used by the product: the agent's CWE is recorded exactly as the agent claimed it.
Parent -> child CWE relabel used to show how much of the 22.7% -> 27.3% re-score is label refinement rather than detection."""
import re
_LDAP = re.compile(r"\bldap\b", re.I); _XPATH = re.compile(r"\bxpath\b", re.I); _SQL = re.compile(r"\bsql\b", re.I)
_OS = re.compile(r"\b(?:os|shell) command\b", re.I); _NOSQL = re.compile(r"\bnosql\b|\bmongo", re.I)
_CHILDREN = {"CWE-943": (("CWE-90", _LDAP), ("CWE-643", _XPATH), ("CWE-89", _SQL)),
             "CWE-74": (("CWE-90", _LDAP), ("CWE-643", _XPATH), ("CWE-78", _OS))}
def refine_cwe(cwe_id, *texts):
    children = _CHILDREN.get(cwe_id or "")
    if not children: return cwe_id
    text = " ".join(t for t in texts if isinstance(t, str))
    if _NOSQL.search(text): return cwe_id
    m = {c for c, p in children if p.search(text)}
    return next(iter(m)) if len(m) == 1 else cwe_id
