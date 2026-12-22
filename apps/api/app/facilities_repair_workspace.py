"""Session-bound fictional repair forms; shared Facilities colours and CSP."""

import base64
import hashlib

from fastapi.responses import HTMLResponse

from apps.api.app.facilities_workspace import ASSETS
from apps.api.app.facilities_workspace import STYLE as WORKSPACE_STYLE

STYLE = (
    WORKSPACE_STYLE
    + "\n#repair-columns{grid-template-columns:1fr}#repair-files{margin-block-start:1rem}#repair-files input[type=file]{width:100%;max-width:100%}#repair-file-text{white-space:pre-wrap;overflow-wrap:anywhere;max-height:24rem;overflow:auto;padding:1rem;border:1px solid currentColor;outline-offset:4px}#repair-files button{white-space:normal;overflow-wrap:anywhere}\n"
)

SCRIPT = (ASSETS / "repairs.js").read_text(encoding="utf-8")


def repair_workspace_page(*, evidence_enabled: bool = False) -> HTMLResponse:
    if type(evidence_enabled) is not bool:
        raise ValueError("Explicit private evidence page opt-in required")
    html = """<!doctype html><html lang="en" dir="ltr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Fictional repair workspace · Dubai Property Developers</title><style>STYLE_VALUE</style></head><body><main>
<header><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub">Facilities · Fictional repair</div></div><button id="repair-language" type="button">العربية</button></header><h1 data-en="Repair notes. Independent review." data-ar="ملاحظات الإصلاح ومراجعة مستقلة.">Repair notes. Independent review.</h1><p data-en="Fictional local exercise only. Notes and supervisor verdicts do not prove a physical repair or close an incident." data-ar="تمرين محلي تجريبي فقط. الملاحظات وقرار المشرف لا تثبت إصلاحاً فعلياً ولا تغلق البلاغ.">Fictional local exercise only. Notes and supervisor verdicts do not prove a physical repair or close an incident.</p>
<nav><a href="/api/v1/membership-auth/facilities/workspace" data-en="Back to saved reports" data-ar="العودة إلى البلاغات المحفوظة">Back to saved reports</a></nav>
<p id="repair-session" role="status" aria-live="polite"></p><button id="repair-refresh" type="button" data-en="Refresh access and clear screen" data-ar="تحديث الصلاحيات ومسح الشاشة">Refresh access and clear screen</button>
<section aria-labelledby="assigned-title"><h2 id="assigned-title" data-en="Your assigned fictional repairs" data-ar="الإصلاحات التجريبية المكلّف بها">Your assigned fictional repairs</h2><p class="hint" data-en="Only current assignments with work permission and an authenticated fictional receipt appear. Opening a record checks access again." data-ar="تظهر فقط التكليفات الحالية ذات صلاحية العمل وإيصال تجريبي موثّق. يُفحص الوصول مجدداً عند فتح السجل.">Only current assignments with work permission and an authenticated fictional receipt appear. Opening a record checks access again.</p><button id="assigned-load" type="button" class="secondary" disabled data-en="Refresh assigned repairs" data-ar="تحديث الإصلاحات المكلّف بها">Refresh assigned repairs</button><p id="assigned-status" role="status" aria-live="polite"></p><ul id="assigned-list" class="records"></ul><button id="assigned-more" type="button" class="secondary" hidden data-en="Read next page" data-ar="قراءة الصفحة التالية">Read next page</button></section>
<section aria-labelledby="review-queue-title"><h2 id="review-queue-title" data-en="Fictional repairs awaiting your review" data-ar="إصلاحات تجريبية بانتظار مراجعتك">Fictional repairs awaiting your review</h2><p class="hint" data-en="Only latest submissions within your current review scope and ready for an independent verdict appear. Opening a record checks access again; nothing is approved from this list." data-ar="تظهر فقط أحدث التسليمات ضمن صلاحية مراجعتك الحالية والجاهزة لقرار مستقل. يُفحص الوصول عند الفتح؛ لا يُعتمد شيء من هذه القائمة.">Only latest submissions within your current review scope and ready for an independent verdict appear. Opening a record checks access again; nothing is approved from this list.</p><button id="review-queue-load" type="button" class="secondary" disabled data-en="Refresh review list" data-ar="تحديث قائمة المراجعة">Refresh review list</button><p id="review-queue-status" role="status" aria-live="polite"></p><ul id="review-queue-list" class="records"></ul><button id="review-queue-more" type="button" class="secondary" hidden data-en="Read next review page" data-ar="قراءة صفحة المراجعة التالية">Read next review page</button></section>
<section aria-labelledby="repair-load-title"><h2 id="repair-load-title" data-en="Open a saved report" data-ar="فتح بلاغ محفوظ">Open a saved report</h2><p class="hint" data-en="Enter its report reference. Access requires the current assignment or explicit supervisor permission, plus an authenticated fictional delivery receipt." data-ar="أدخل مرجع البلاغ. يتطلب الوصول التكليف الحالي أو صلاحية مشرف صريحة وإيصال تسليم تجريبي موثّق.">Enter its report reference. Access requires the current assignment or explicit supervisor permission, plus an authenticated fictional delivery receipt.</p><form id="repair-load-form"><label for="repair-incident" data-en="Report reference" data-ar="مرجع البلاغ">Report reference</label><input id="repair-incident" required maxlength="36" dir="ltr"><button id="repair-load" type="submit" class="secondary" disabled data-en="Read saved repair" data-ar="قراءة الإصلاح المحفوظ">Read saved repair</button></form></section>
<p id="repair-status" role="status" aria-live="polite"></p>
<section id="repair-record" hidden aria-labelledby="repair-record-title"><h2 id="repair-record-title" data-en="Saved fictional repair" data-ar="الإصلاح التجريبي المحفوظ">Saved fictional repair</h2><p id="repair-binding" class="reference" dir="ltr"></p><strong id="repair-state"></strong><p id="repair-notes" class="record-text" dir="auto"></p><p id="repair-evidence" class="record-text" dir="auto"></p><p id="repair-verdict" class="record-text" dir="auto"></p><p id="repair-access" class="hint"></p></section>
FILE_PANEL_VALUE<div class="grid" id="repair-columns"><section id="repair-submit-section" hidden aria-labelledby="repair-submit-title"><h2 id="repair-submit-title" data-en="Assigned technician notes" data-ar="ملاحظات الفني المكلّف">Assigned technician notes</h2><form id="repair-submit-form"><fieldset id="repair-submit-fields"><label for="repair-note-input" data-en="Fictional repair notes" data-ar="ملاحظات الإصلاح التجريبي">Fictional repair notes</label><textarea id="repair-note-input" required maxlength="3000" dir="auto"></textarea><label for="repair-evidence-input" data-en="Evidence narrative (text only)" data-ar="وصف الدليل (نص فقط)">Evidence narrative (text only)</label><textarea id="repair-evidence-input" required maxlength="1000" dir="auto"></textarea><p class="hint" data-en="No files or photos are uploaded here. Keep real resident details out of this exercise." data-ar="لا تُرفع ملفات أو صور هنا. لا تدخل بيانات سكان حقيقية في هذا التمرين.">No files or photos are uploaded here. Keep real resident details out of this exercise.</p><label class="check"><input id="repair-submit-confirm" type="checkbox"><span data-en="I confirm these are fictional local repair notes." data-ar="أؤكد أن هذه ملاحظات إصلاح محلية تجريبية.">I confirm these are fictional local repair notes.</span></label><button id="repair-submit" type="submit" class="primary" disabled data-en="Save fictional repair notes" data-ar="حفظ ملاحظات الإصلاح التجريبي">Save fictional repair notes</button></fieldset></form></section>
<section id="repair-review-section" hidden aria-labelledby="repair-review-title"><h2 id="repair-review-title" data-en="Independent supervisor verdict" data-ar="قرار مشرف مستقل">Independent supervisor verdict</h2><form id="repair-review-form"><fieldset id="repair-review-fields"><label for="repair-choice" data-en="Verdict for this exact submission" data-ar="القرار لهذا التسليم المحدد">Verdict for this exact submission</label><select id="repair-choice"><option value="verified" data-en="Verify fictional notes" data-ar="توثيق الملاحظات التجريبية">Verify fictional notes</option><option value="rejected" data-en="Reject and request a new submission" data-ar="رفض وطلب تسليم جديد">Reject and request a new submission</option></select><label for="repair-reason-input" data-en="Supervisor reason" data-ar="سبب قرار المشرف">Supervisor reason</label><textarea id="repair-reason-input" required maxlength="1000" dir="auto"></textarea><label class="check"><input id="repair-review-confirm" type="checkbox"><span data-en="I reviewed this exact fictional submission. This does not close the incident." data-ar="راجعت هذا التسليم التجريبي المحدد. هذا لا يغلق البلاغ.">I reviewed this exact fictional submission. This does not close the incident.</span></label><button id="repair-review" type="submit" class="primary" disabled data-en="Save immutable verdict" data-ar="حفظ قرار ثابت">Save immutable verdict</button></fieldset></form></section></div>
<footer data-en="Local fictional work only. Maintenance dispatch, private file uploads and incident closure remain disconnected." data-ar="عمل محلي تجريبي فقط. إرسال الصيانة ورفع الملفات الخاصة وإغلاق البلاغ غير متصلة.">Local fictional work only. Maintenance dispatch, private file uploads and incident closure remain disconnected.</footer>
</main><script>SCRIPT_VALUE</script></body></html>"""

    html = html.replace(
        "FILE_PANEL_VALUE",
        '<section id="repair-files" hidden aria-labelledby="repair-files-title"><h2 id="repair-files-title" data-en="Private text attachments" data-ar="مرفقات نصية خاصة">Private text attachments</h2><p class="hint" data-en="Fictional local files only: up to five UTF-8 .txt files, 1-4096 bytes each. Use English letters or numbers in filenames. Arabic and English text are supported. Photos and PDFs are not supported." data-ar="ملفات محلية تجريبية فقط: حتى خمسة ملفات UTF-8 بامتداد .txt وحجم 1-4096 بايت لكل ملف. استخدم حروفاً إنجليزية أو أرقاماً في الاسم. يدعم النص العربية والإنجليزية. الصور وملفات PDF غير مدعومة.">Fictional local files only: up to five UTF-8 .txt files, 1-4096 bytes each. Use English letters or numbers in filenames. Arabic and English text are supported. Photos and PDFs are not supported.</p><p class="hint" data-en="File-aware supervisor verdicts are not connected yet. Reading a file is not an approval; attached submissions cannot receive a verdict." data-ar="قرارات المشرف المرتبطة بالملفات غير متصلة بعد. قراءة ملف ليست موافقة؛ لا يمكن إصدار قرار لتسليم ذي مرفقات.">File-aware supervisor verdicts are not connected yet. Reading a file is not an approval; attached submissions cannot receive a verdict.</p><button id="repair-files-load" type="button" class="secondary" disabled data-en="Read attachment list" data-ar="قراءة قائمة المرفقات">Read attachment list</button><p id="repair-file-status" role="status" aria-live="polite"></p><ul id="repair-file-list" class="records"></ul><h3 id="repair-file-name" dir="auto"></h3><pre id="repair-file-text" class="record-text" dir="auto" tabindex="-1" hidden aria-label="Private attachment text"></pre><form id="repair-file-form" hidden><fieldset id="repair-file-fields" disabled><label for="repair-file-input" data-en="Choose a fictional text file" data-ar="اختر ملفاً نصياً تجريبياً">Choose a fictional text file</label><input id="repair-file-input" type="file" accept=".txt,text/plain"><label class="check"><input id="repair-file-confirm" type="checkbox"><span data-en="I confirm this file contains fictional local repair evidence only." data-ar="أؤكد أن هذا الملف يحتوي فقط على دليل إصلاح محلي تجريبي.">I confirm this file contains fictional local repair evidence only.</span></label><button id="repair-file-upload" type="submit" class="primary" disabled data-en="Save private text file" data-ar="حفظ ملف نصي خاص">Save private text file</button></fieldset></form></section>'
        if evidence_enabled
        else "",
    )
    if evidence_enabled:
        import re

        html = re.sub(
            r"<footer.*?</footer>",
            '<footer data-en="Local fictional work only. Maintenance dispatch and incident closure remain disconnected." data-ar="عمل محلي تجريبي فقط. إرسال الصيانة وإغلاق البلاغ غير متصلين.">Local fictional work only. Maintenance dispatch and incident closure remain disconnected.</footer>',
            html,
        )
        html = re.sub(
            r'<p class="hint" data-en="No files or photos.*?</p>',
            '<p class="hint" data-en="This form saves narrative text. Use the separate attachment panel for permitted .txt files. Keep real resident details out of this exercise." data-ar="يحفظ هذا النموذج الوصف النصي. استخدم قسم المرفقات المنفصل لملفات .txt المسموح بها. لا تدخل بيانات سكان حقيقية.">This form saves narrative text. Use the separate attachment panel for permitted .txt files. Keep real resident details out of this exercise.</p>',
            html,
        )

    def digest(value: str) -> str:
        return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()

    return HTMLResponse(
        html.replace("STYLE_VALUE", STYLE).replace("SCRIPT_VALUE", SCRIPT),
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'sha256-"
            + digest(SCRIPT)
            + "'; style-src 'sha256-"
            + digest(STYLE)
            + "'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        },
    )
