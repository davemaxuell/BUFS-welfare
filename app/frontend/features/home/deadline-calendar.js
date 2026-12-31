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

  // The same deadline needs the same name in every file. FNV-1a keeps source addresses out of it and, unlike SubtleCrypto,
  // also works over plain HTTP.
  function uid(id) {
    let hash = 0xcbf29ce484222325n;
    for (const byte of encoder.encode(id)) hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 0x100000001b3n);
    return hash.toString(16).padStart(16, '0') + '@bufs-assistant.invalid';
  }

  function download(deadlines) {
    if (!deadlines.length) return;
    const now = new Date();
    // A calendar replaces an event only with a later revision of it.
    const revision = Math.floor(now / 1000);
    const events = deadlines.map(({ id, day, time, title }) => {
      const start = time ? 'DTSTART:' + stamp(new Date(day + 'T' + time + ':00+09:00'))
        : 'DTSTART;VALUE=DATE:' + day.replaceAll('-', '');
      return ['BEGIN:VEVENT', 'UID:' + uid(id), 'SEQUENCE:' + revision, 'DTSTAMP:' + stamp(now), start, 'TRANSP:TRANSPARENT',
        'SUMMARY:' + escape(title), 'END:VEVENT'];
    });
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
