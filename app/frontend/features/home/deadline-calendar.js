'use strict';

/** A one-time iCalendar file, made entirely in this browser. */
const DeadlineCalendar = (() => {
  const encoder = new TextEncoder();
  const stamp = (date) => date.toISOString().slice(0, 19).replace(/[-:]/g, '') + 'Z';

  // RFC 5545 counts bytes, including the space on each continuation line.
  function fold(line) {
    let text = '';
    let length = 0;
    for (const char of line) {
      const bytes = encoder.encode(char).length;
      if (length + bytes > 75) {
        text += '\r\n ';
        length = 1;
      }
      text += char;
      length += bytes;
    }
    return text;
  }

  function escape(value) {
    return value.replace(/[\\;,]/g, '\\$&').replace(/\r\n?|\n/g, '\\n').replace(/[\u0000-\u001f\u007f]/g, ' ');
  }

  async function uid(key) {
    // Keep source addresses out of the file. Plain HTTP away from localhost can lack SubtleCrypto.
    const bytes = crypto.subtle ? new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(key)))
      : crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('') + '@bufs-assistant.invalid';
  }

  async function download(deadlines) {
    if (!deadlines.length) return;
    const now = stamp(new Date());
    const events = await Promise.all(deadlines.map(async ({ key, day, time, title }) => {
      const start = time ? 'DTSTART:' + stamp(new Date(day + 'T' + time + ':00+09:00'))
        : 'DTSTART;VALUE=DATE:' + day.replaceAll('-', '');
      return ['BEGIN:VEVENT', 'UID:' + await uid(key), 'DTSTAMP:' + now, start, 'TRANSP:TRANSPARENT',
        'SUMMARY:' + escape(title), 'END:VEVENT'];
    }));
    const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//BUFS Student Assistant//Deadlines//EN',
      ...events.flat(), 'END:VCALENDAR', ''];
    const file = new Blob([lines.map(fold).join('\r\n')], { type: 'text/calendar;charset=utf-8' });
    const href = URL.createObjectURL(file);
    const link = h('a', { href, download: 'bufs-deadlines.ics', hidden: true });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(href), 60_000);
  }

  return { download };
})();
