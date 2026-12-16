"""First connected local intake screen, served within the existing member-session boundary."""

import base64
import hashlib
from pathlib import Path

from fastapi.responses import HTMLResponse

from apps.api.app.recipient_review import STYLE as SHARED_STYLE

ASSETS = Path(__file__).with_name("facilities_assets")
STYLE = SHARED_STYLE + "\n" + (ASSETS / "workspace.css").read_text(encoding="utf-8")
SCRIPT = (ASSETS / "workspace.js").read_text(encoding="utf-8")


def workspace_page(*, setup_enabled: bool = False) -> HTMLResponse:
    html = """<!doctype html><html lang="en" dir="ltr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Facilities · Saved reports · Dubai Property Developers</title><style>STYLE_VALUE</style></head><body><main>
<header><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub" data-en="Facilities · Saved reports" data-ar="المرافق · البلاغات المحفوظة">Facilities · Saved reports</div></div><button id="language" type="button" class="secondary" lang="ar">العربية</button></header>
<span class="badge" data-en="Local fictional workspace" data-ar="مساحة عمل محلية تجريبية">Local fictional workspace</span>
<h1 data-en="Every report. A clear next step." data-ar="كل بلاغ. وخطوة تالية واضحة.">Every report. A clear next step.</h1>
<p data-en="Report a fictional water leak and follow its saved versions. Only records within your current access are shown." data-ar="أبلغ عن تسرب مياه تجريبي وتابع نسخه المحفوظة. تظهر فقط السجلات ضمن صلاحياتك الحالية.">Report a fictional water leak and follow its saved versions. Only records within your current access are shown.</p>
<div class="tools"><button id="signout" type="button" class="secondary" data-en="Sign out of Facilities" data-ar="تسجيل الخروج من المرافق">Sign out of Facilities</button><a id="member-entry" href="/api/v1/membership-auth/facilities/entry" hidden data-en="Return to member entry" data-ar="العودة إلى دخول العضو">Return to member entry</a><button id="refresh" class="secondary" type="button" data-en="Refresh access and reports" data-ar="تحديث الصلاحيات والبلاغات">Refresh access and reports</button></div>
<p id="identity" class="identity" dir="auto"></p><div id="status" class="status" role="status" aria-live="polite" data-en="Checking your current access…" data-ar="جارٍ التحقق من صلاحياتك الحالية…">Checking your current access…</div>
<div class="grid"><div class="stack"><section aria-labelledby="new-title"><h2 id="new-title" data-en="Report a water leak" data-ar="الإبلاغ عن تسرب مياه">Report a water leak</h2>
<p class="hint" data-en="Use fictional details only. An urgent flag does not contact emergency services or dispatch a technician." data-ar="استخدم تفاصيل تجريبية فقط. لا يتصل تنبيه الاستعجال بالطوارئ ولا يرسل فنياً.">Use fictional details only. An urgent flag does not contact emergency services or dispatch a technician.</p>
<p id="no-locations" class="empty" data-en="No reporting locations are available within your current access. Ask your administrator to review your location grant." data-ar="لا توجد مواقع إبلاغ ضمن صلاحياتك الحالية. اطلب من المسؤول مراجعة إذن الموقع.">No reporting locations are available within your current access. Ask your administrator to review your location grant.</p>
<form id="report-form"><fieldset id="report-fields" disabled><label for="location" data-en="Permitted location" data-ar="الموقع المصرح">Permitted location</label><select id="location" required><option value="">Choose a permitted location</option></select>
<label for="description" data-en="What did you notice?" data-ar="ما الذي لاحظته؟">What did you notice?</label><textarea id="description" required maxlength="3000" dir="auto"></textarea>
<label class="check"><input id="urgent" type="checkbox"><span data-en="Flag this fictional report as urgent" data-ar="تمييز هذا البلاغ التجريبي بالعاجل">Flag this fictional report as urgent</span></label>
<button id="submit-report" type="submit" class="primary" data-en="Save report" data-ar="حفظ البلاغ">Save report</button></fieldset></form>
<button id="retry-report" type="button" class="secondary" hidden data-en="Retry the same report" data-ar="إعادة محاولة البلاغ نفسه">Retry the same report</button>
<button id="more-report" type="button" class="secondary" hidden data-en="Load more reporting locations" data-ar="تحميل المزيد من مواقع الإبلاغ">Load more reporting locations</button>
<div id="receipt" class="receipt" role="status" hidden><strong id="receipt-state"></strong><div id="receipt-id" class="reference" dir="ltr"></div></div>
</section><section aria-labelledby="queue-title"><h2 id="queue-title" data-en="Your accessible reports" data-ar="البلاغات المتاحة لك">Your accessible reports</h2><p id="queue-status" class="hint" role="status"></p><ul id="queue" class="records"></ul><button id="more-queue" type="button" class="secondary" hidden data-en="Load more saved reports" data-ar="تحميل المزيد من البلاغات المحفوظة">Load more saved reports</button></section></div>
<section aria-labelledby="detail-title"><h2 id="detail-title" data-en="Saved report details" data-ar="تفاصيل البلاغ المحفوظ">Saved report details</h2><p class="hint" data-en="Choose a saved report to read its current version. Your available actions depend on current server-checked access." data-ar="اختر بلاغاً محفوظاً لقراءة نسخته الحالية. تعتمد الإجراءات المتاحة على الصلاحيات الحالية المتحقق منها.">Choose a saved report to read its current version. Your available actions depend on current server-checked access.</p>
<p id="record-status" class="status" role="status" aria-live="polite"></p><button id="more-review" type="button" class="secondary" hidden data-en="Load more permitted review locations" data-ar="تحميل المزيد من مواقع المراجعة المصرحة">Load more permitted review locations</button>
<div id="record" hidden><p id="record-id" class="reference" dir="ltr"></p><p><span data-en="Saved version" data-ar="النسخة المحفوظة">Saved version</span> <strong id="record-version"></strong> · <strong id="record-stage"></strong></p><div id="saved-description" class="record-text" dir="auto"></div><p id="saved-question" class="record-text warning" dir="auto" hidden></p><button id="reload-record" type="button" class="secondary" data-en="Reload saved report" data-ar="إعادة تحميل البلاغ المحفوظ">Reload saved report</button>
<section aria-labelledby="history-title"><h3 id="history-title" data-en="Report history" data-ar="سجل البلاغ">Report history</h3><p class="hint" data-en="Read-only saved versions, newest first. Times use Dubai time. Actor references identify the account that saved each version." data-ar="نسخ محفوظة للقراءة فقط، الأحدث أولاً. الأوقات بتوقيت دبي. تحدد مراجع الحسابات من حفظ كل نسخة.">Read-only saved versions, newest first. Times use Dubai time. Actor references identify the account that saved each version.</p><button id="load-history" type="button" class="secondary" data-en="Load report history" data-ar="تحميل سجل البلاغ">Load report history</button><p id="history-status" role="status" aria-live="polite"></p><ol id="history" class="records"></ol><button id="more-history" type="button" class="secondary" hidden data-en="Load older versions" data-ar="تحميل نسخ أقدم">Load older versions</button></section>
<section aria-labelledby="assessment-title"><h3 id="assessment-title" data-en="Manual assessment" data-ar="التقييم اليدوي">Manual assessment</h3><p class="hint" data-en="One immutable assessment per reported version. This records a human review, not approval, a safety determination, an urgent notification or dispatch. Request updated report details if a correction is needed." data-ar="تقييم ثابت واحد لكل نسخة مُبلّغ عنها. يسجل مراجعة بشرية وليس اعتماداً أو تحديداً للسلامة أو إشعاراً عاجلاً أو تكليفاً. اطلب تفاصيل محدثة إذا لزم التصحيح.">One immutable assessment per reported version. This records a human review, not approval, a safety determination, an urgent notification or dispatch. Request updated report details if a correction is needed.</p><button id="load-assessment" type="button" class="secondary" data-en="Check assessment for this version" data-ar="التحقق من تقييم هذه النسخة">Check assessment for this version</button><p id="assessment-status" role="status" aria-live="polite"></p><div id="saved-assessment" hidden><p id="assessment-reference" class="reference" dir="ltr"></p><p id="assessment-findings" class="record-text" dir="auto"></p><p id="assessment-action" class="record-text" dir="auto"></p><p id="assessment-urgency"></p></div><form id="assessment-form" hidden><fieldset id="assessment-fields"><label for="findings" data-en="Manual findings" data-ar="نتائج المراجعة اليدوية">Manual findings</label><textarea id="findings" required maxlength="3000" dir="auto"></textarea><label for="proposed-action" data-en="Proposed action for later approval" data-ar="الإجراء المقترح للاعتماد لاحقاً">Proposed action for later approval</label><textarea id="proposed-action" required maxlength="1000" dir="auto"></textarea><label for="assessed-urgency" data-en="Reviewer urgency assessment" data-ar="تقييم الاستعجال من المراجع">Reviewer urgency assessment</label><select id="assessed-urgency"><option value="routine" data-en="Routine review" data-ar="مراجعة اعتيادية">Routine review</option><option value="urgent" data-en="Urgent review — no alert sent" data-ar="مراجعة عاجلة — دون إرسال تنبيه">Urgent review — no alert sent</option></select><button id="save-assessment" type="submit" class="primary" data-en="Save immutable assessment" data-ar="حفظ تقييم ثابت">Save immutable assessment</button></fieldset></form></section>
<form id="edit-form" class="fields" hidden><fieldset id="edit-fields"><h3 data-en="Update your report" data-ar="تحديث بلاغك">Update your report</h3><label for="edit-description" data-en="Your updated details" data-ar="تفاصيلك المحدّثة">Your updated details</label><textarea id="edit-description" required maxlength="3000" dir="auto"></textarea><label class="check"><input id="edit-urgent" type="checkbox"><span data-en="Keep the urgent flag" data-ar="الاحتفاظ بتنبيه الاستعجال">Keep the urgent flag</span></label><button id="save-revision" type="submit" class="primary" data-en="Save a new version" data-ar="حفظ نسخة جديدة">Save a new version</button></fieldset></form>
<form id="detail-form" class="fields" hidden><fieldset id="detail-fields"><h3 data-en="Request missing details" data-ar="طلب تفاصيل ناقصة">Request missing details</h3><label for="question" data-en="Question for the reporter" data-ar="سؤال لصاحب البلاغ">Question for the reporter</label><textarea id="question" required maxlength="1000" dir="auto"></textarea><button id="request-details" type="submit" class="primary" data-en="Save detail request" data-ar="حفظ طلب التفاصيل">Save detail request</button></fieldset></form></div></section></div>
<footer data-en="This local intake screen saves reports and detail requests. Notifications, maintenance dispatch and repair closure are not connected. Identity-provider assertions are synthetic for this exercise." data-ar="تحفظ شاشة الإبلاغ المحلية البلاغات وطلبات التفاصيل. لم يتم ربط الإشعارات أو تكليف الصيانة أو إغلاق الإصلاح. بيانات إثبات الهوية تجريبية لهذا الاختبار.">This local intake screen saves reports and detail requests. Notifications, maintenance dispatch and repair closure are not connected. Identity-provider assertions are synthetic for this exercise.</footer>
</main><script>SCRIPT_VALUE</script></body></html>"""
    html = html.replace("STYLE_VALUE", STYLE).replace("SCRIPT_VALUE", SCRIPT)

    if setup_enabled:
        html = html.replace(
            '<div class="tools">',
            '<nav><a id="admin-registry" href="/api/v1/membership-auth/facilities/setup/workspace" hidden data-en="Organization location registry" data-ar="سجل مواقع المؤسسة">Organization location registry</a></nav><div class="tools">',
            1,
        )

    def digest(value: str) -> str:
        return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()

    return HTMLResponse(
        html,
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
