/**
 * StackWatch Gmail relay (Google Apps Script).
 *
 * Render's free plan blocks SMTP, so the backend sends email over HTTPS to this
 * script, and the script sends it from YOUR Gmail account with MailApp.
 * Free limit for gmail.com accounts: 100 recipients per day.
 *
 * Setup:
 *  1. Open https://script.google.com while signed in to the Gmail you send from,
 *     click "New project", delete the sample code and paste this whole file.
 *  2. Project Settings (gear icon) > Script Properties > Add script property:
 *       Property: RELAY_SECRET    Value: a long random password (keep it secret)
 *  3. Deploy > New deployment > type "Web app":
 *       Execute as:      Me
 *       Who has access:  Anyone
 *     Click Deploy and allow the permissions (if Google shows "Google hasn't verified
 *     this app": Advanced > Go to project). Copy the Web app URL (ends with /exec).
 *  4. On Render (stackwatch-api > Environment) add:
 *       GMAIL_SCRIPT_URL    = the /exec URL
 *       GMAIL_SCRIPT_SECRET = the same password as RELAY_SECRET
 *
 * The password lives in Script Properties, so it is never part of this code.
 */

function doPost(e) {
  try {
    var data = JSON.parse(e.postData.contents);
    var secret = PropertiesService.getScriptProperties().getProperty('RELAY_SECRET');
    if (!secret || data.secret !== secret) {
      return reply_({ ok: false, error: 'unauthorized' });
    }
    var options = { name: data.from_name || 'StackWatch' };
    if (data.html) {
      options.htmlBody = data.html;
    }
    MailApp.sendEmail(String(data.to), String(data.subject), String(data.text || ''), options);
    return reply_({ ok: true, remaining_today: MailApp.getRemainingDailyQuota() });
  } catch (err) {
    return reply_({ ok: false, error: String(err) });
  }
}

function doGet() {
  return reply_({ ok: true, service: 'StackWatch Gmail relay' });
}

function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON
  );
}
