/**
 * Clutch Clips Gaming — one consolidated report email per day.
 * Install under the channel's business Google account. See INSTALL.md.
 * The six-hour milestone check only records events; it never sends milestone emails.
 */
var CC = {
  CHANNEL_ID: 'UCtjwzaBO1A0p4OHulGyU9-A',
  FALLBACK_EMAIL: 'clipitup2655@gmail.com',
  TZ: 'Asia/Tokyo',
  DAY: 86400000,
  EARNINGS: 'https://contentrewards.com/c/earnings',
  YT: 'https://www.youtube.com/channel/UCtjwzaBO1A0p4OHulGyU9-A',
  IG: 'https://www.instagram.com/clutchclipsgaming1/',
  STUDIO: 'https://studio.youtube.com/channel/UCtjwzaBO1A0p4OHulGyU9-A/monetization',
  ADSENSE: 'https://adsense.google.com/',
  CAMPAIGNS: {
    Lacy: 'https://contentrewards.com/c/campaigns/9994e5a7-0b76-4ff9-92ee-3d86a9640abf',
    Tyr: 'https://contentrewards.com/c/campaigns/206c3009-e2eb-4e9f-bfc8-9270efdd382c',
    YourRAGE: 'https://contentrewards.com/c/campaigns/0649d617-c731-43ea-a825-5860c7e2b59f',
    TrollHeim: 'https://contentrewards.com/c/campaigns/8d3ea365-38c8-4aec-aa03-cd1f97a3fad3'
  },
  KNOWN: {
    'oaIgMgQJz-0': {format:'Lacy', submitted:true},
    'n-2Nb8e57FU': {format:'Lacy', submitted:true},
    'eiCp4mRcnSc': {format:'Lacy', submitted:true},
    'p-t7e2pFXGg': {format:'Tyr', submitted:true},
    '-FzL2NXtUP8': {format:'Tyr', submitted:true},
    'HZbjDCu-IOo': {format:'YourRAGE', submitted:false, ineligible:true}
  }
};

/* ---------- Public entry points ---------- */

/** Run once from the editor. Safe to rerun: recreates triggers and keeps saved history. */
function setup() {
  return withLock_(function () {
    var p = props_();
    var errors = [];
    try {
      var handlers = {dailyReport:true, milestoneCheck:true, weeklySummary:true};
      ScriptApp.getProjectTriggers().forEach(function (t) {
        if (handlers[t.getHandlerFunction()]) ScriptApp.deleteTrigger(t);
      });
      ScriptApp.newTrigger('dailyReport').timeBased().everyDays(1).atHour(20)
        .inTimezone(CC.TZ).create();
      ScriptApp.newTrigger('milestoneCheck').timeBased().everyHours(6).create();

      if (p.getProperty('ACTION_ITEMS') === null && !p.getProperty('SETUP_SEEDED')) {
        p.setProperty('ACTION_ITEMS', JSON.stringify([{
          title: 'Create GitHub account (1 minute)',
          link: 'https://github.com/signup',
          steps: [
            'Tap Continue with Google',
            'Choose clipitup2655@gmail.com',
            'Username: clutchclipsgaming',
            'Skip plan/survey screens — no card or phone needed'
          ]
        }]));
      }
      p.setProperty('SETUP_SEEDED', '1');

      // The first and every subsequent automatic email is the same consolidated daily report.
      // Rerunning setup on a day already reported does not send a duplicate.
      if (p.getProperty('LAST_DAILY_DAY') !== day_(Date.now())) {
        return runDaily_();
      }
      Logger.log('Triggers recreated. Today\'s daily email was already sent; no duplicate sent.');
      return true;
    } catch (e) {
      errors.push('setup: ' + err_(e));
      recordErrors_(errors);
      sendErrorSummary_(errors);
      return false;
    }
  }, 'setup');
}

/** Daily around 20:00 JST. */
function dailyReport(e) {
  return withLock_(function () {
    try {
      var triggered = e && e.triggerUid;
      // An initial or manual report earlier in the day must not cancel the evening report.
      if (triggered && props_().getProperty('LAST_TRIGGERED_DAILY_DAY') === day_(Date.now())) {
        Logger.log('Today\'s evening email was already sent. Skipping duplicate.');
        return true;
      }
      var result = runDaily_();
      if (triggered && result) props_().setProperty('LAST_TRIGGERED_DAILY_DAY',day_(Date.now()));
      return result;
    } catch (err) {
      var errors = ['dailyReport: ' + err_(err)];
      recordErrors_(errors);
      sendErrorSummary_(errors);
      return false;
    }
  }, 'dailyReport');
}

/** Every six hours. Records milestones only. */
function milestoneCheck() {
  return withLock_(function () {
    var errors = [];
    try {
      var data = null;
      try { data = fetchChannel_(); } catch (e) { errors.push('YouTube: ' + err_(e)); }
      var cr = null;
      try { cr = fetchContentRewards_(); } catch (e) { errors.push('Content Rewards email: ' + err_(e)); }
      if (data) {
        errors = errors.concat(data.warnings);
        detectMilestones_(data, getAnalytics_());
      }
      if (cr) detectRewardEmails_(cr);
      recordErrors_(errors);
      return true;
    } catch (e) {
      errors.push('milestoneCheck: ' + err_(e));
      recordErrors_(errors);
      return false;
    }
  }, 'milestoneCheck');
}

/**
 * Builds the weekly section and writes it to the execution log.
 * It does not send an email; Monday's dailyReport appends this section automatically.
 */
function weeklySummary() {
  return withLock_(function () {
    try {
      var data = fetchChannel_();
      var doc = makeDoc_();
      appendWeekly_(doc, data, withDeltas_(data, reportSnapshot_()),
        reportHistory_());
      Logger.log(doc.text.join('\n'));
      return doc.text.join('\n');
    } catch (e) {
      recordErrors_(['weeklySummary: ' + err_(e)]);
      return '';
    }
  }, 'weeklySummary');
}

/** Add or replace an open action item (matched by title). Does not send an email. */
function addActionItem(title, link, steps) {
  return withLock_(function () {
    var item = normalizeAction_(title, link, steps);
    var items = getActions_();
    var found = false;
    items = items.map(function (x) {
      if (x.title === item.title) { found = true; return item; }
      return x;
    });
    if (!found) items.push(item);
    saveActions_(items);
    return items.length;
  }, 'addActionItem', true);
}

/** Remove an open action item by its exact title. */
function clearActionItem(title) {
  return withLock_(function () {
    var items = getActions_();
    var next = items.filter(function (x) { return x.title !== title; });
    saveActions_(next);
    return items.length !== next.length;
  }, 'clearActionItem', true);
}

/** Only for genuinely urgent one-offs. No trigger calls this function. */
function sendActionEmail(title, link, steps) {
  try {
    var item = normalizeAction_(title, link, steps);
    var doc = makeDoc_();
    appendAction_(doc, item, true);
    doc.p('Only complete this on the official website. Never enter credit card details for verification.');
    deliver_('Clutch Clips: ACTION NEEDED', doc);
    return true;
  } catch (e) {
    var errors = ['sendActionEmail: ' + err_(e)];
    recordErrors_(errors);
    sendErrorSummary_(errors);
    return false;
  }
}

/** Stop all scheduled reports. Does not delete history. */
function stopReporting() {
  var handlers = {dailyReport:true, milestoneCheck:true, weeklySummary:true, submitAlerts:true};
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (handlers[t.getHandlerFunction()]) ScriptApp.deleteTrigger(t);
  });
}

/* ---------- Storage and utilities ---------- */

function props_() { return PropertiesService.getScriptProperties(); }

function err_(e) {
  return String(e && e.message ? e.message : e).slice(0, 500);
}

function withLock_(fn, name, rethrow) {
  var lock = null;
  var held = false;
  try {
    lock = LockService.getScriptLock();
    held = lock.tryLock(30000);
    if (!held) throw new Error('Another run is still in progress. This run will be retried by the next scheduled trigger.');
    return fn();
  } catch (e) {
    if (rethrow) throw e;
    var errors = [name + ': ' + err_(e)];
    recordErrors_(errors);
    if (name === 'dailyReport' || name === 'setup') sendErrorSummary_(errors);
    return false;
  } finally {
    if (held) {
      try { lock.releaseLock(); } catch (ignore) {}
    }
  }
}

/** Chunk large JSON values below the 9 KB per-property limit, using alternating generations. */
function readData_(key, fallback) {
  var p = props_();
  var metaRaw = p.getProperty(key + '_META');
  if (!metaRaw) return fallback;
  var meta = JSON.parse(metaRaw);
  var keys = [];
  for (var i = 0; i < meta.n; i++) keys.push(key + '_' + meta.g + '_' + i);
  var all = p.getProperties();
  var s = '';
  keys.forEach(function (k) {
    if (typeof all[k] !== 'string') throw new Error('Saved data is incomplete: ' + key);
    s += all[k];
  });
  return JSON.parse(s);
}

function writeData_(key, value) {
  var p = props_();
  var oldRaw = p.getProperty(key + '_META');
  var old = oldRaw ? JSON.parse(oldRaw) : null;
  var g = old && old.g === 'a' ? 'b' : 'a';
  var s = JSON.stringify(value);
  var chunks = [];
  for (var i = 0; i < s.length;) {
    var end = Math.min(s.length, i + 2000);
    if (end < s.length) {
      var c = s.charCodeAt(end - 1);
      if (c >= 0xD800 && c <= 0xDBFF) end--;
    }
    chunks.push(s.slice(i, end));
    i = end;
  }
  var values = {};
  chunks.forEach(function (chunk, i) { values[key + '_' + g + '_' + i] = chunk || ' '; });
  if (chunks.length) p.setProperties(values, false);
  p.setProperty(key + '_META', JSON.stringify({g:g, n:chunks.length}));
  if (old) {
    for (var j = 0; j < old.n; j++) {
      try { p.deleteProperty(key + '_' + old.g + '_' + j); } catch (ignore) {}
    }
  }
}

function day_(ms) { return Utilities.formatDate(new Date(ms), CC.TZ, 'yyyy-MM-dd'); }
function stamp_(ms) { return Utilities.formatDate(new Date(ms), CC.TZ, 'd MMM yyyy, HH:mm') + ' JST'; }
function shortDay_(ms) {
  var months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  var d = day_(ms).split('-');
  return Number(d[2]) + ' ' + months[Number(d[1]) - 1];
}
function n_(x) {
  var v = Number(x);
  return isFinite(v) ? v : 0;
}
function fmt_(x) {
  var v = n_(x);
  var sign = v < 0 ? '-' : '';
  return sign + String(Math.abs(Math.round(v))).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}
function delta_(x) {
  if (x === null || typeof x === 'undefined') return '—';
  return (x > 0 ? '+' : '') + fmt_(x);
}
function money_(x) { return '$' + n_(x).toFixed(2); }
function esc_(x) {
  return String(x === null || typeof x === 'undefined' ? '' : x)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function safeUrl_(url) {
  var s = String(url || '').trim();
  return /^https?:\/\/[^\s<>"']+$/i.test(s) ? s : '';
}
function link_(url, label) {
  var u = safeUrl_(url);
  return u ? '<a href="' + esc_(u) + '" style="color:#174ea6;text-decoration:underline;">' + esc_(label) + '</a>' : esc_(label);
}
function button_(url, label) {
  var u = safeUrl_(url);
  if (!u) return '';
  return '<a href="' + esc_(u) + '" style="display:inline-block;background:#1558d6;color:#ffffff;' +
    'padding:13px 20px;margin:6px 0;border-radius:8px;text-decoration:none;font-size:16px;font-weight:bold;">' +
    esc_(label || 'Open') + '</a>';
}
function normalizeSteps_(steps) {
  if (steps === null || typeof steps === 'undefined') return [];
  if (!Array.isArray(steps)) steps = [steps];
  return steps.map(function (s) { return String(s); });
}
function normalizeAction_(title, link, steps) {
  title = String(title || '').trim();
  if (!title) throw new Error('Action item needs a title.');
  if (!safeUrl_(link)) throw new Error('Action item needs an http or https link.');
  return {title:title, link:safeUrl_(link), steps:normalizeSteps_(steps)};
}
function getActions_() {
  var raw = props_().getProperty('ACTION_ITEMS');
  if (!raw) return [];
  var items = JSON.parse(raw);
  if (!Array.isArray(items)) throw new Error('ACTION_ITEMS must be a JSON list.');
  return items.map(function (x) { return normalizeAction_(x.title, x.link, x.steps); });
}
function saveActions_(items) {
  var s = JSON.stringify(items);
  if (s.length > 2200) {
    // Conservative check: properties are limited to 9 KB. Use UTF-8 byte count.
    var bytes = unescape(encodeURIComponent(s)).length;
    if (bytes > 8500) throw new Error('ACTION_ITEMS is too large. Clear completed items first.');
  }
  props_().setProperty('ACTION_ITEMS', s);
}
function videoUrl_(id) { return 'https://youtube.com/shorts/' + encodeURIComponent(id); }

/* ---------- YouTube ---------- */

function classify_(v) {
  if (CC.KNOWN[v.id]) return CC.KNOWN[v.id].format;
  var t = String(v.title || '');
  if (/\blacy\b/i.test(t)) return 'Lacy';
  if (/\btyr\b/i.test(t)) return 'Tyr';
  if (/\byour\s*rage\b/i.test(t)) return 'YourRAGE';
  if (/\btroll\s*heim\b/i.test(t)) return 'TrollHeim';
  return 'Other';
}

function fetchChannel_() {
  if (typeof YouTube === 'undefined') {
    throw new Error('YouTube Data API advanced service is not enabled. Add YouTube Data API v3 under Services.');
  }
  var started = Date.now();
  var channel = null;
  var fields = 'snippet,statistics,contentDetails';
  try {
    var mine = YouTube.Channels.list(fields, {mine:true});
    var found = (mine && mine.items || []).filter(function (c) { return c.id === CC.CHANNEL_ID; });
    if (found.length) channel = found[0];
  } catch (e) {
    // Brand-channel authorization may expose the personal channel; fall back to the fixed ID.
  }
  if (!channel) {
    var direct = YouTube.Channels.list(fields, {id:CC.CHANNEL_ID});
    if (direct && direct.items && direct.items.length) channel = direct.items[0];
  }
  if (!channel) throw new Error('Channel ' + CC.CHANNEL_ID + ' was not found.');

  var uploads = channel.contentDetails && channel.contentDetails.relatedPlaylists &&
    channel.contentDetails.relatedPlaylists.uploads;
  if (!uploads) uploads = 'UU' + CC.CHANNEL_ID.slice(2);

  var warnings = [];
  var videos = [];
  var seen = {};
  var complete = true;
  var token = '';

  function addVideos(ids) {
    ids = ids.filter(function (id) {
      if (!id || seen[id]) return false;
      seen[id] = true;
      return true;
    });
    if (!ids.length) return;
    var res = YouTube.Videos.list('snippet,statistics,status,contentDetails', {id:ids.join(',')});
    (res && res.items || []).forEach(function (v) {
      var status = v.status && v.status.privacyStatus;
      if (status && status !== 'public') return;
      var sn = v.snippet || {};
      var st = v.statistics || {};
      var item = {
        id:v.id,
        title:sn.title || '(untitled)',
        published:Date.parse(sn.publishedAt || '') || 0,
        views:n_(st.viewCount),
        likes:n_(st.likeCount),
        comments:n_(st.commentCount),
        duration:v.contentDetails && v.contentDetails.duration || ''
      };
      item.format = classify_(item);
      videos.push(item);
    });
  }

  try {
    do {
      var opts = {playlistId:uploads, maxResults:50};
      if (token) opts.pageToken = token;
      var page = YouTube.PlaylistItems.list('contentDetails', opts);
      addVideos((page && page.items || []).map(function (x) {
        return x.contentDetails && x.contentDetails.videoId;
      }));
      token = page && page.nextPageToken || '';
      if (token && Date.now() - started > 180000) {
        complete = false;
        warnings.push('YouTube: video scan stopped early to stay within the script time limit. Totals for the channel are still complete.');
        break;
      }
    } while (token);
  } catch (e) {
    if (n_(channel.statistics && channel.statistics.videoCount) === 0 && /playlistNotFound|cannot be found|not found/i.test(err_(e))) {
      // A new channel may not have an uploads playlist yet.
    } else if (!videos.length) {
      try {
        // Fallback only: YouTube search uses substantially more quota.
        var search = YouTube.Search.list('id', {
          channelId:CC.CHANNEL_ID, type:'video', order:'date', maxResults:50
        });
        addVideos((search && search.items || []).map(function (x) {
          return x.id && x.id.videoId;
        }));
        complete = false;
        warnings.push('YouTube: uploads playlist failed; showing only recent clips from search. ' + err_(e));
      } catch (e2) {
        throw new Error('Could not read channel videos: ' + err_(e));
      }
    } else {
      complete = false;
      warnings.push('YouTube: only part of the video list could be read. ' + err_(e));
    }
  }

  videos.sort(function (a,b) { return b.published - a.published; });
  var stats = channel.statistics || {};
  return {
    time:Date.now(),
    title:channel.snippet && channel.snippet.title || 'Clutch Clips Gaming',
    subs:stats.hiddenSubscriberCount ? null : n_(stats.subscriberCount),
    // YouTube's channel-level count can lag behind individual video counts.
    views:Math.max(n_(stats.viewCount), videos.reduce(function (sum,v) { return sum + n_(v.views); },0)),
    count:n_(stats.videoCount),
    videos:videos,
    complete:complete,
    warnings:warnings
  };
}

function getAnalytics_() {
  var now = Date.now();
  var end = Utilities.formatDate(new Date(now), 'America/Los_Angeles', 'yyyy-MM-dd');
  var start = Utilities.formatDate(new Date(now - 89 * CC.DAY), 'America/Los_Angeles', 'yyyy-MM-dd');
  var metrics = ['engagedViews', 'views'];
  for (var i = 0; i < metrics.length; i++) {
    try {
      if (typeof YouTubeAnalytics === 'undefined') break;
      var q = {
        ids:'channel==' + CC.CHANNEL_ID,
        startDate:start,
        endDate:end,
        metrics:metrics[i],
        dimensions:'creatorContentType'
      };
      var res = YouTubeAnalytics.Reports.query(q);
      if (!res || (!res.rows && !res.columnHeaders)) continue;
      var headers = (res.columnHeaders || []).map(function (h) { return h.name; });
      var typeIdx = headers.indexOf('creatorContentType');
      var valIdx = headers.indexOf(metrics[i]);
      if (typeIdx < 0 || valIdx < 0) continue;
      var total = 0;
      (res.rows || []).forEach(function (r) {
        if (String(r[typeIdx]).toUpperCase() === 'SHORTS') total += n_(r[valIdx]);
      });
      return {
        views:total,
        approximate:true,
        fallback:false,
        label:'Approximate Shorts ' + (metrics[i] === 'engagedViews' ? 'engaged views' : 'views') +
          ' in the last 90 days (YouTube Analytics; data can lag by a few days)'
      };
    } catch (e) {
      // Try the other metric, then lifetime views. Analytics may not be available for a brand channel.
    }
  }
  return null;
}

function yppThreshold_() {
  // YouTube announced that new creators need 20M Shorts views from Feb 1, 2027.
  return day_(Date.now()) >= '2027-02-01' ? 20000000 : 10000000;
}

/* ---------- Content Rewards Gmail ---------- */

function fetchContentRewards_() {
  var threads;
  try {
    threads = GmailApp.search('from:contentrewards newer_than:2d', 0, 30);
  } catch (e) {
    if (permissionError_(e)) return restFetchContentRewards_();
    throw e;
  }
  var cutoff = Date.now() - 2 * CC.DAY;
  var out = [];
  var seen = {};
  var allMessages = [];
  try {
    (threads || []).forEach(function (thread) {
      allMessages = allMessages.concat(thread.getMessages());
    });
  } catch (e) {
    if (permissionError_(e)) return restFetchContentRewards_();
    throw e;
  }
  [{getMessages:function () { return allMessages; }}].forEach(function (thread) {
    thread.getMessages().forEach(function (m) {
      var from = String(m.getFrom() || '');
      var date = m.getDate().getTime();
      var id = m.getId();
      if (date < cutoff || seen[id] || !/contentrewards/i.test(from)) return;
      if (m.isDraft && m.isDraft()) return;
      seen[id] = true;
      var subject = String(m.getSubject() || '(no subject)');
      // Do not copy authentication messages into reports.
      if (/verification code|one[- ]time|security code|password|sign[- ]in|log[- ]in|\botp\b/i.test(subject)) {
        subject = 'Content Rewards account security or sign-in message';
        out.push({id:id, date:date, subject:subject, body:'', private:true});
        return;
      }
      var body = '';
      try { body = String(m.getPlainBody() || '').slice(0, 8000); } catch (e) { body = ''; }
      out.push({id:id, date:date, subject:subject.replace(/\s+/g,' ').slice(0,180), body:body});
    });
  });
  out.sort(function (a,b) { return b.date - a.date; });
  return out;
}

function detectMoney_(m) {
  if (m.private) return null;
  var subject = m.subject;
  var text = subject + '\n' + m.body;
  // Remove common footer content before looking for transactional statements.
  var lines = text.split(/\r?\n/).map(function (s) { return s.trim(); }).filter(Boolean);

  var patterns = [
    /(?:ready|available)\s+(?:for|to)\s+(?:withdraw(?:al)?|payout)/i,
    /(?:you\s+can|you\s+may)\s+(?:now\s+)?withdraw/i,
    /(?:withdraw|withdrawals?|payouts?|earnings|funds|balance)\s+(?:(?:is|are|now|currently)\s+){0,3}(?:available|ready|unlocked)/i,
    /(?:available|withdrawable)\s+(?:balance|earnings|funds)/i,
    /(?:credited|added)\s+to\s+your\s+(?:balance|account|wallet)/i,
    /(?:payout|withdrawal)\s+(?:has\s+been\s+)?approved/i
  ];
  var availableWithoutAmount = false;
  for (var i = 0; i < lines.length; i++) {
    var sentences = lines[i].split(/(?<=[.!?])\s+/);
    for (var j = 0; j < sentences.length; j++) {
      var s = sentences[j];
      if (!patterns.some(function (p) { return p.test(s); })) continue;
      if (/\b(not|no|cannot|can't|unable|failed|rejected|once|when|until|if|will be|after)\b/i.test(s)) continue;
      var amountMatch = s.match(/(?:US\$|\$|USD\s*|¥|JPY\s*)\s*\d[\d,]*(?:\.\d{1,2})?/i) ||
        s.match(/\d[\d,]*(?:\.\d{1,2})?\s*(?:USD|JPY)\b/i);
      if (amountMatch) {
        var numeric = Number(amountMatch[0].replace(/[^\d.]/g,''));
        if (numeric === 0) continue;
      }
      if (amountMatch) return {amount:amountMatch[0]};
      availableWithoutAmount = true;
    }
  }
  return availableWithoutAmount ? {amount:''} : null;
}

/* ---------- Milestones ---------- */

function crSteps_() {
  return [
    'Simple step-by-step guide: https://clutchclipsgaming.github.io/autoclip/money.html',
    'Open ' + CC.EARNINGS + ' and sign in with clipitup2655@gmail.com.',
    'Check that the clip is approved and that the withdrawal balance covers any minimum shown there. View counts alone are not confirmed earnings.',
    'If no payout method exists, choose one payout method offered by Content Rewards and add only that one. It should lead to your single bank account in Japan. If a method already exists, keep using it.',
    'Complete any identity or tax verification the official payout provider requests. Do not enter credit card details for verification; if a service requires a card, stop and do not continue with that service.',
    'Tap Withdraw, review the amount and any fee, and confirm. Check your bank or chosen payout account, and keep the payout email for your tax records in Japan.'
  ];
}

function yppSteps_(lower) {
  var steps = [
    'Open YouTube Studio > Earn and confirm that YouTube shows you as eligible. The counts in this email are estimates.',
    'Switch to the Clutch Clips Gaming channel, then open YouTube Studio > Earn > Apply (Apply Now) and accept the base terms.',
    'Link your existing AdSense for YouTube account or create one from YouTube Studio. Select Japan as the country. Enter your legal details only privately in AdSense; keep the public channel name as Clutch Clips Gaming.',
    'In AdSense, complete identity verification and enter the verification PIN Google mails to your address.',
    'As a resident of Japan, open AdSense > Payments > US tax info and submit the W-8BEN form if requested.',
    'In AdSense > Payments, add your one Japanese bank account. Use that same bank account as the final destination for Content Rewards earnings.',
    lower ?
      'After YouTube approves the channel, turn on the fan-funding features you want (such as memberships or Super Thanks). This lower tier does not by itself enable Shorts ad revenue.' :
      'After YouTube approves the channel, accept the Shorts Monetization Module and any other monetization modules shown in YouTube Studio > Earn.',
    'AdSense pays automatically after the month closes, once your balance reaches the payment threshold shown in AdSense and all verification is complete.',
    'Keep records of payments for your Japanese tax return.'
  ];
  return steps;
}

function milestoneState_() {
  return readData_('MILESTONES', {seen:{}, pending:[], emails:{}});
}

function addMilestone_(state, key, item) {
  if (state.seen[key]) return;
  state.seen[key] = Date.now();
  item.key = key;
  item.time = Date.now();
  state.pending.push(item);
}

function yourRageTotal_(data) {
  return data.videos.filter(function (v) {
    return v.format === 'YourRAGE' && !(CC.KNOWN[v.id] && CC.KNOWN[v.id].ineligible);
  }).reduce(function (sum,v) { return sum + v.views; },0);
}

function tyrEstimate_(v) {
  if (v.views < 2000) return 0;
  return Math.min(250, v.views / 1000 * 2);
}

function detectMilestones_(data, analytics) {
  var state = milestoneState_();
  data.videos.forEach(function (v) {
    var known = CC.KNOWN[v.id] || {};
    if (v.views >= 500) {
      if (v.format === 'Lacy') {
        addMilestone_(state, '500_' + v.id, {
          kind:'cr',
          name:'500 views — ' + v.title,
          detail:'This Lacy clip reached the 500-view minimum. ' +
            (known.submitted ? 'It was recorded as submitted on the day it was posted; confirm its status.' :
              'Ensure it is submitted at ' + CC.CAMPAIGNS.Lacy + '. Lacy submissions are required within 30 minutes of posting.') +
            ' This is not money available to withdraw: the Lacy pool depends on approved audience views, 1.5M total approved views across participants, and closes Jan 21, 2027.',
          link:CC.CAMPAIGNS.Lacy
        });
      } else {
        addMilestone_(state, '500_' + v.id, {
          kind:'cr',
          name:'500 views — ' + v.title,
          detail:v.title + ' reached ' + fmt_(v.views) + ' views. ' +
            (v.format === 'Tyr' ? 'This is a Tyr clip; Tyr starts paying at 2,000 eligible views. Do not submit it to the Lacy pool.' :
              known.ineligible ? 'This clip was recorded as not eligible for a campaign, so these views do not generate campaign earnings.' :
              v.format === 'YourRAGE' ? 'Only submitted and approved YourRAGE clips count toward its 250,000-view total. Do not submit this clip to Lacy unless Lacy is its primary focus.' :
              'This is a view milestone, not confirmed earnings. Submit only to a campaign whose rules this clip meets.'),
          link:CC.CAMPAIGNS[v.format] || CC.EARNINGS
        });
      }
    }
    if (v.format === 'Tyr' && v.views >= 2000) {
      addMilestone_(state, 'tyr_' + v.id, {
        kind:'cr',
        name:'Tyr payout threshold — ' + v.title,
        detail:fmt_(v.views) + ' YouTube views. Estimated Tyr earnings: ' + money_(tyrEstimate_(v)) +
          ' at $2 per 1,000 eligible views (minimum $4, maximum $250). ' +
          'Content Rewards must approve the clip; Tyr also requires at least 0.8% engagement and 40% Tier-1 audience. Keep the post up for at least 30 days.',
        link:CC.CAMPAIGNS.Tyr,
        collect:'Content Rewards — estimated ' + money_(tyrEstimate_(v)) + ' from Tyr (confirm approval and available balance)'
      });
    }
    if (v.format === 'TrollHeim' && v.views >= 2000) {
      addMilestone_(state, 'troll_' + v.id, {
        kind:'cr',
        name:'TrollHeim payout threshold — ' + v.title,
        detail:'TrollHeim pays $2 per 1,000 eligible Tier-1 views, starting at 2,000 valid views. Check the submitted clip in Content Rewards.',
        link:CC.CAMPAIGNS.TrollHeim
      });
    }
  });

  var rage = yourRageTotal_(data);
  if (rage >= 250000) {
    addMilestone_(state, 'rage_250000', {
      kind:'cr',
      name:'YourRAGE — 250,000 views',
      detail:'YourRAGE clips on YouTube total ' + fmt_(rage) + ' views. Only approved submitted clips count. The pool pays after Jan 22, 2027.',
      link:CC.CAMPAIGNS.YourRAGE
    });
  }

  [[10000,'10K'],[100000,'100K'],[1000000,'1M']].forEach(function (m) {
    if (data.views >= m[0]) {
      addMilestone_(state, 'views_' + m[0], {
        kind:'growth',
        name:m[1] + ' total channel views',
        detail:'The channel has ' + fmt_(data.views) + ' total views. Channel views do not automatically pay money until YouTube monetization is approved.',
        link:CC.STUDIO
      });
    }
  });
  [[100,'100'],[500,'500'],[1000,'1,000']].forEach(function (m) {
    if (data.subs !== null && data.subs >= m[0]) {
      addMilestone_(state, 'subs_' + m[0], {
        kind:'growth',
        name:m[1] + ' subscribers',
        detail:'The channel has ' + fmt_(data.subs) + ' subscribers.',
        link:CC.STUDIO
      });
    }
  });

  var y = analytics || {
    views:data.views,
    fallback:true,
    label:'Lifetime channel views (YouTube Analytics unavailable; this is not a 90-day Shorts count)'
  };
  var recentUploads = data.videos.filter(function (v) { return v.published >= Date.now() - 90 * CC.DAY; }).length;
  if (data.subs !== null && data.subs >= 500 && y.views >= 3000000 &&
      (recentUploads >= 3 || !data.complete)) {
    addMilestone_(state, 'ypp_lower', {
      kind:'ypp_lower',
      name:'Possible YouTube Partner Program eligibility — fan funding',
      detail:fmt_(data.subs) + ' subscribers and ' + fmt_(y.views) + ' views. ' + y.label + '.',
      link:CC.STUDIO
    });
  }
  if (data.subs !== null && data.subs >= 1000) {
    var threshold = yppThreshold_();
    if (y.views >= 10000000 && threshold > 10000000) {
      addMilestone_(state, 'ypp_10m_progress', {
        kind:'growth',
        name:'1,000 subscribers and 10M Shorts views',
        detail:'YouTube raised the ad-revenue requirement for new creators to 20M qualified Shorts views in 90 days from Feb 1, 2027. Check YouTube Studio > Earn. ' + y.label + '.',
        link:CC.STUDIO
      });
    }
    if (y.views >= threshold) {
      addMilestone_(state, 'ypp_ads', {
        kind:'ypp_ads',
        name:'Possible YouTube Partner Program eligibility — ad revenue',
        detail:fmt_(data.subs) + ' subscribers and ' + fmt_(y.views) + ' views. ' + y.label + '.',
        link:CC.STUDIO
      });
    }
  }
  writeData_('MILESTONES', state);
}

function detectRewardEmails_(messages) {
  var state = milestoneState_();
  messages.slice().reverse().forEach(function (m) {
    if (state.emails[m.id]) return;
    state.emails[m.id] = Date.now();
    if (m.private) return;
    var text = m.subject + '\n' + m.body;
    var available = detectMoney_(m);
    if (/payout|earnings|approved/i.test(text) || available) {
      var negative = /not approved|rejected|declined|failed|denied/i.test(m.subject);
      var item = {
        kind:'cr',
        name:'Content Rewards — ' + m.subject,
        detail:'Content Rewards sent this email on ' + stamp_(m.date) + '. ' +
          (negative ? 'Open the email and check the reason. ' : '') +
          'Check the earnings page to see whether any balance is actually available.',
        link:CC.EARNINGS
      };
      if (available && !negative) {
        item.collect = 'Content Rewards — ' +
          (available.amount || 'amount not stated; check the earnings page');
      }
      addMilestone_(state, 'email_' + m.id, item);
    }
  });
  // The Gmail query covers only two days. Retain older deduplication keys for seven days.
  Object.keys(state.emails).forEach(function (id) {
    if (Date.now() - state.emails[id] > 7 * CC.DAY) {
      delete state.emails[id];
      delete state.seen['email_' + id];
    }
  });
  writeData_('MILESTONES', state);
}

/* ---------- Email document ---------- */

function makeDoc_() {
  var d = {html:[], text:[]};
  d.raw = function (html, text) { d.html.push(html); d.text.push(text); };
  d.h = function (title) {
    d.raw('<h2 style="font-size:18px;margin:24px 0 8px;padding-top:12px;border-top:1px solid #e5e7eb;color:#111827;">' +
      esc_(title) + '</h2>', '\n' + title);
  };
  d.p = function (text) {
    d.raw('<p style="font-size:15px;line-height:1.5;margin:8px 0;color:#1f2937;overflow-wrap:anywhere;">' +
      esc_(text) + '</p>', String(text));
  };
  d.ol = function (items) {
    if (!items || !items.length) return;
    d.raw('<ol style="padding-left:22px;margin:8px 0;font-size:15px;line-height:1.5;color:#1f2937;">' +
      items.map(function (s) { return '<li style="margin:5px 0;overflow-wrap:anywhere;">' + esc_(s) + '</li>'; }).join('') +
      '</ol>', items.map(function (s,i) { return (i+1) + '. ' + s; }).join('\n'));
  };
  d.ul = function (items) {
    if (!items || !items.length) return;
    d.raw('<ul style="padding-left:22px;margin:8px 0;font-size:15px;line-height:1.5;color:#1f2937;">' +
      items.map(function (s) { return '<li style="margin:5px 0;overflow-wrap:anywhere;">' + esc_(s) + '</li>'; }).join('') +
      '</ul>', items.map(function (s) { return '- ' + s; }).join('\n'));
  };
  d.button = function (url,label) {
    var b = button_(url,label);
    if (b) d.raw('<p style="margin:8px 0 12px;">' + b + '</p>', (label || 'Open') + ': ' + url);
  };
  return d;
}

function appendAction_(doc, item, urgent) {
  var begin = urgent ? 'Action required: ' : '';
  doc.raw('<div style="margin:8px 0 14px;"><div style="font-size:15px;font-weight:bold;color:#111827;">' +
    esc_(begin + item.title) + '</div><div>' + button_(item.link,'Open and complete') + '</div></div>',
    begin + item.title + '\n' + item.link);
  doc.ol(item.steps);
}

function recipient_() {
  var email = '';
  try { email = Session.getEffectiveUser().getEmail() || ''; } catch (e) {}
  return email || CC.FALLBACK_EMAIL;
}

function deliver_(subject, doc) {
  var html = '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>' +
    '<body style="margin:0;padding:0;background:#f3f4f6;">' +
    '<div style="max-width:640px;margin:0 auto;padding:16px;background:#ffffff;font-family:Arial,Helvetica,sans-serif;color:#111827;">' +
    doc.html.join('') + '</div></body></html>';
  sendMail_(subject,doc.text.join('\n'),html);
}

function permissionError_(e) {
  return /permission|not sufficient|insufficient.*scope|access.*denied|authorization is required|not authorized/i.test(err_(e));
}

function gmailRest_(path, method, payload) {
  var options = {
    method:method || 'get',
    headers:{Authorization:'Bearer ' + ScriptApp.getOAuthToken()},
    muteHttpExceptions:true
  };
  if (payload) {
    options.contentType='application/json';
    options.payload=JSON.stringify(payload);
  }
  var res=UrlFetchApp.fetch('https://gmail.googleapis.com/gmail/v1/users/me/' + path,options);
  var code=res.getResponseCode();
  if (code<200 || code>=300) throw new Error('Gmail API returned HTTP ' + code + '.');
  return JSON.parse(res.getContentText() || '{}');
}

function restFetchContentRewards_() {
  var list=gmailRest_('messages?maxResults=30&q=' + encodeURIComponent('from:contentrewards newer_than:2d'));
  var cutoff=Date.now()-2*CC.DAY;
  var out=[];
  (list.messages || []).forEach(function (entry) {
    var m=gmailRest_('messages/' + encodeURIComponent(entry.id) + '?format=full');
    var headers={};
    (m.payload && m.payload.headers || []).forEach(function (h) {
      headers[String(h.name).toLowerCase()]=h.value;
    });
    var date=n_(m.internalDate);
    if(date<cutoff || !/contentrewards/i.test(headers.from || '')) return;
    var subject=String(headers.subject || '(no subject)');
    if (/verification code|one[- ]time|security code|password|sign[- ]in|log[- ]in|\botp\b/i.test(subject)) {
      out.push({id:m.id,date:date,subject:'Content Rewards account security or sign-in message',body:'',private:true});
      return;
    }
    var plain=[],html=[];
    function walk(part) {
      if(!part) return;
      if(part.body && part.body.data && (part.mimeType==='text/plain' || part.mimeType==='text/html')) {
        var decoded=Utilities.newBlob(Utilities.base64DecodeWebSafe(part.body.data)).getDataAsString('UTF-8');
        if(part.mimeType==='text/plain') plain.push(decoded);
        else html.push(decoded.replace(/<style[\s\S]*?<\/style>/gi,'').replace(/<br\s*\/?>|<\/p>|<\/div>/gi,'\n').replace(/<[^>]+>/g,' '));
      }
      (part.parts || []).forEach(walk);
    }
    walk(m.payload);
    out.push({
      id:m.id,date:date,subject:subject.replace(/\s+/g,' ').slice(0,180),
      body:(plain.length?plain.join('\n'):html.length?html.join('\n'):String(m.snippet || '')).slice(0,8000)
    });
  });
  out.sort(function(a,b){return b.date-a.date;});
  return out;
}

function sendMail_(subject,text,html) {
  var to=recipient_();
  try {
    GmailApp.sendEmail(to,subject,text,{htmlBody:html,name:'Clutch Clips Gaming'});
  } catch(e) {
    // Fallback to the Gmail REST API only when Apps Script rejects the narrower Gmail scopes.
    if(!permissionError_(e)) throw e;
    sendRestMail_(to,subject,text,html);
  }
}

// Encode Unicode explicitly: Apps Script's string encoding can corrupt emoji surrogate pairs.
function utf8Base64_(value, webSafe) {
  var s = String(value), bytes = [];
  for (var i = 0; i < s.length; i++) {
    var c = s.charCodeAt(i);
    if (c >= 0xD800 && c <= 0xDBFF) {
      var d = i + 1 < s.length ? s.charCodeAt(i + 1) : 0;
      if (d >= 0xDC00 && d <= 0xDFFF) {
        c = 0x10000 + ((c - 0xD800) << 10) + (d - 0xDC00);
        i++;
      } else c = 0xFFFD;
    } else if (c >= 0xDC00 && c <= 0xDFFF) c = 0xFFFD;
    if (c < 0x80) bytes.push(c);
    else if (c < 0x800) bytes.push(0xC0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) bytes.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else bytes.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  var alphabet = webSafe ? 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' :
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  var out = [];
  for (var j = 0; j < bytes.length; j += 3) {
    var a = bytes[j], b = j + 1 < bytes.length ? bytes[j + 1] : 0, c2 = j + 2 < bytes.length ? bytes[j + 2] : 0;
    out.push(alphabet[a >> 2]);
    out.push(alphabet[((a & 3) << 4) | (b >> 4)]);
    out.push(j + 1 < bytes.length ? alphabet[((b & 15) << 2) | (c2 >> 6)] : '=');
    out.push(j + 2 < bytes.length ? alphabet[c2 & 63] : '=');
  }
  return out.join('');
}

function sendRestMail_(to,subject,text,html) {
  function encode(s) {
    return utf8Base64_(s,false).replace(/.{76}/g,'$&\r\n');
  }
  var boundary='clutch_clips_' + Date.now();
  var mime=[
    'From: Clutch Clips Gaming <' + to + '>',
    'To: ' + to,
    'Subject: =?UTF-8?B?' + utf8Base64_(subject,false) + '?=',
    'MIME-Version: 1.0',
    'Content-Type: multipart/alternative; boundary="' + boundary + '"',
    '',
    '--' + boundary,
    'Content-Type: text/plain; charset=UTF-8',
    'Content-Transfer-Encoding: base64',
    '',
    encode(text),
    '--' + boundary,
    'Content-Type: text/html; charset=UTF-8',
    'Content-Transfer-Encoding: base64',
    '',
    encode(html),
    '--' + boundary + '--',
    ''
  ].join('\r\n');
  gmailRest_('messages/send','post',{
    raw:utf8Base64_(mime,true)
  });
}

/* ---------- Comparisons ---------- */

function snapshot_(data, previous) {
  var videos = {};
  data.videos.forEach(function (v) { videos[v.id] = v.views; });
  if (!data.complete && previous && previous.videos) {
    Object.keys(previous.videos).forEach(function (id) {
      if (!Object.prototype.hasOwnProperty.call(videos,id)) videos[id] = previous.videos[id];
    });
  }
  return {
    time:data.time,
    views:data.views,
    subs:data.subs,
    count:data.count,
    videos:videos
  };
}

function normalizeSnapshot_(snap) {
  if (!snap) return snap;
  var copy = Object.assign({},snap);
  var sum = 0;
  Object.keys(snap.videos || {}).forEach(function (id) { sum += n_(snap.videos[id]); });
  copy.views = Math.max(n_(snap.views),sum);
  return copy;
}

function reportSnapshot_() {
  return normalizeSnapshot_(readData_('DAILY_SNAPSHOT',null));
}

function reportHistory_() {
  return readData_('HISTORY',[]).map(normalizeSnapshot_);
}

function videoDelta_(v, base) {
  if (!base) return null;
  if (base.videos && Object.prototype.hasOwnProperty.call(base.videos,v.id)) {
    return v.views - n_(base.videos[v.id]);
  }
  if (v.published && v.published >= base.time - 1000) return v.views;
  return null;
}

function withDeltas_(data, base) {
  return data.videos.map(function (v) {
    var d = videoDelta_(v,base);
    var copy = {};
    Object.keys(v).forEach(function (k) { copy[k] = v[k]; });
    copy.delta = d;
    return copy;
  });
}

function weeklyBase_(history) {
  if (!history.length) return null;
  var target = Date.now() - 7 * CC.DAY;
  // Choose the saved snapshot closest to seven days ago, preferring one at or before the target
  // when the difference is small.
  var best = history[0];
  history.forEach(function (h) {
    if (Math.abs(h.time - target) < Math.abs(best.time - target)) best = h;
  });
  return best;
}

function saveHistory_(history, snap) {
  var today = day_(snap.time);
  var next = history.filter(function (h) {
    return day_(h.time) !== today && h.time >= snap.time - 9 * CC.DAY;
  });
  next.push(snap);
  next.sort(function (a,b) { return a.time - b.time; });
  // Keep storage bounded as the channel grows. Prefer to remove middle snapshots.
  while (next.length > 2 && JSON.stringify(next).length > 60000) {
    // Keep the snapshot nearest seven days ago, the previous day, and today.
    var target = snap.time - 7 * CC.DAY;
    var keepIdx = 0;
    for (var i=0;i<next.length;i++) {
      if (Math.abs(next[i].time-target) < Math.abs(next[keepIdx].time-target)) keepIdx=i;
    }
    var remove = -1;
    for (var j=0;j<next.length-2;j++) {
      if (j !== keepIdx) { remove=j; break; }
    }
    if (remove < 0) remove = 0;
    next.splice(remove,1);
  }
  return next;
}

/* ---------- Daily report ---------- */

function campaignText_(v) {
  var known = CC.KNOWN[v.id] || {};
  if (known.ineligible) return 'Not eligible for a campaign';
  var submitted = known.submitted ? 'Submitted on posting day. ' : '';
  if (v.format === 'Lacy') {
    return submitted + (v.views >= 500 ?
      'Lacy pool: 500-view minimum reached; check submission and approval.' :
      'Lacy pool: ' + fmt_(500-v.views) + ' views to 500.');
  }
  if (v.format === 'Tyr') {
    return submitted + (v.views >= 2000 ?
      'Tyr: payout threshold reached; estimated ' + money_(tyrEstimate_(v)) + ', subject to approval.' :
      'Tyr: ' + fmt_(2000-v.views) + ' views to 2,000 ($2 per 1,000 eligible views).');
  }
  if (v.format === 'YourRAGE') return 'YourRAGE pool: counts only if submitted and approved.';
  if (v.format === 'TrollHeim') {
    return v.views >= 2000 ? 'TrollHeim: 2,000-view threshold reached; Tier-1 views and approval required.' :
      'TrollHeim: ' + fmt_(2000-v.views) + ' views to 2,000.';
  }
  return 'No campaign identified from the title.';
}

function runDaily_() {
  var now = Date.now();
  var errors = [];
  var data = null;
  var cr = null;
  var analytics = null;
  var actions = [];

  try {
    data = fetchChannel_();
    errors = errors.concat(data.warnings);
    analytics = getAnalytics_();
    detectMilestones_(data,analytics);
  } catch (e) {
    errors.push('YouTube: ' + err_(e));
  }
  try {
    cr = fetchContentRewards_();
    detectRewardEmails_(cr);
  } catch (e) {
    errors.push('Content Rewards email: ' + err_(e));
  }
  try { actions = getActions_(); } catch (e) { errors.push('Action items: ' + err_(e)); }
  try {
    submitGroups_(submitPending_()).forEach(function (group) {
      actions.unshift({
        title:'Submit ' + group.clips.length + (group.clips.length === 1 ? ' clip' : ' clips') +
          ' to ' + group.name + ' before ' +
          Utilities.formatDate(new Date(Math.min.apply(null,group.clips.map(function (c) { return c.deadline; }))),CC.TZ,'HH:mm:ss') + ' JST',
        link:group.helper,
        steps:SUBMIT.STEPS,
        videoLinks:group.videos
      });
    });
  } catch (e) { Logger.log('Submit reminders unavailable: ' + err_(e)); }

  // Self-supervisor health and learning notes from the public repo (read-only).
  var health = null, insights = null;
  try { health = fetchRepoJson_('state/health.json'); } catch (e) { Logger.log('health.json unavailable: ' + err_(e)); }
  try { insights = fetchRepoJson_('state/insights.json'); } catch (e) { Logger.log('insights.json unavailable: ' + err_(e)); }
  if (health && Array.isArray(health.action_items)) {
    health.action_items.forEach(function (a) {
      if (!a || !a.title || !safeUrl_(a.link)) return;
      if (actions.some(function (x) { return x.title === a.title; })) return;
      actions.push({title:String(a.title), link:safeUrl_(a.link), steps:normalizeSteps_(a.steps)});
    });
  }

  var previous = reportSnapshot_();
  var history = reportHistory_();
  var state = milestoneState_();
  var pending = state.pending;
  // Keep the email below Gmail's clipping size. Remaining milestones roll into the next daily email.
  var ordered = pending.filter(function (m) { return !!m.collect; })
    .concat(pending.filter(function (m) { return !m.collect; }));
  var shown = ordered.slice(0,12);
  var remaining = ordered.slice(12);
  var collections = shown.filter(function (m) { return !!m.collect; });

  var clips = data ? withDeltas_(data,previous) : [];
  var gain = data && previous ? data.views - previous.views : null;
  var doc = makeDoc_();

  // The email must open with these three status lines, before any details.
  if (actions.length) {
    doc.raw('<div style="font-size:17px;font-weight:bold;line-height:1.4;margin:0 0 6px;color:#b45309;">Action required: Yes — ' +
      esc_(actions[0].title) + (actions.length > 1 ? ' (+' + (actions.length-1) + ' more)' : '') +
      '</div>', 'Action required: Yes — ' + actions[0].title +
      (actions.length > 1 ? ' (+' + (actions.length-1) + ' more)' : ''));
    actions.forEach(function (a,i) {
      if (a.videoLinks) {
        doc.raw(a.videoLinks.map(function (v) {
          return '<div style="font-size:18px;line-height:1.5;overflow-wrap:anywhere;">' + esc_(v) + '</div>';
        }).join(''), a.videoLinks.join('\n'));
        doc.button(a.link,'Copy link & open campaign');
        doc.ol(a.steps);
      } else if (i === 0) {
        doc.button(a.link,'Open and complete');
        doc.ol(a.steps);
      } else {
        appendAction_(doc,a,false);
      }
    });
  } else {
    status_(doc,'Action required: No',false);
  }

  if (shown.length) {
    status_(doc,'Milestone: Achieved — ' + shown.map(function (m) { return m.name; }).join('; ') +
      (remaining.length ? '; plus ' + remaining.length + ' more saved for the next daily email' : ''),true);
  } else {
    status_(doc,'Milestone: None today',false);
  }

  if (collections.length) {
    // Multiple emails can describe the same balance, so do not add amounts together.
    var explicit = collections.filter(function (m) { return m.key.indexOf('email_') === 0; });
    var choice = explicit.length ? explicit[explicit.length-1] : collections[collections.length-1];
    var text = 'Money to collect: Yes — ' + choice.collect;
    if (collections.length > 1) text += ' Other collection milestones are listed below; check the total on Content Rewards.';
    status_(doc,text,true);
    doc.ol(crSteps_());
    doc.button(CC.EARNINGS,'Open Content Rewards earnings');
  } else {
    status_(doc,'Money to collect: No',false);
  }

  if (health && health.status) {
    var hAge = health.updated_at ? (now - Date.parse(health.updated_at)) / 3600000 : null;
    var hText = 'Autopilot health: ' + String(health.status) +
      (health.lines && health.lines.length ? ' — ' + health.lines.slice(0,4).join(' ') : '') +
      (hAge !== null && hAge > 36 ? ' (last check ' + Math.round(hAge) + ' h ago)' : '');
    status_(doc, hText, String(health.status) !== 'ok');
  } else {
    status_(doc, 'Autopilot health: not reported yet', false);
  }
  if (insights && insights.learned_this_week) status_(doc, String(insights.learned_this_week), false);

  try {
    appendDashboard_(doc, data, previous, reportHistory_(), analytics, health, collections, gain);
  } catch (e) { Logger.log('Dashboard unavailable: ' + err_(e)); }

  doc.h('Clutch Clips Gaming — ' + stamp_(now));
  if (data) {
    doc.p('Subscribers: ' + (data.subs === null ? 'hidden' : fmt_(data.subs)) +
      ' · Total views: ' + fmt_(data.views) + ' · Videos: ' + fmt_(data.count));
    if (previous) {
      doc.p('Since last daily report (' + stamp_(previous.time) + '): ' + delta_(gain) + ' views · ' +
        (data.subs !== null && previous.subs !== null ? delta_(data.subs-previous.subs) : '—') + ' subscribers');
    } else {
      doc.p('First report: this saves the starting point. Tomorrow\'s email will show views gained since this report.');
    }

    var recent = clips.slice(0,20);
    var candidates;
    var topLabel;
    if (previous) {
      candidates = clips.filter(function (v) { return v.delta !== null && v.delta > 0; })
        .sort(function (a,b) { return b.delta-a.delta; });
      topLabel = 'Top clip since last report';
    } else {
      candidates = clips.slice().sort(function (a,b) { return b.views-a.views; });
      topLabel = 'Top clip so far';
    }
    doc.h(topLabel);
    if (candidates.length) {
      var top = candidates[0];
      doc.raw('<p style="font-size:15px;line-height:1.5;margin:8px 0;">' + link_(videoUrl_(top.id),top.title) +
        '<br>' + esc_(fmt_(top.views) + ' views · ' + fmt_(top.likes) + ' likes' +
        (previous ? ' · ' + delta_(top.delta) + ' views' : '')) + '</p>',
        top.title + ': ' + fmt_(top.views) + ' views, ' + fmt_(top.likes) + ' likes' +
        (previous ? ', ' + delta_(top.delta) + ' views' : ''));
    } else {
      doc.p(data.videos.length ? 'No clips gained views since the last report.' : 'No public clips found.');
    }

    doc.h('Recent clips');
    if (recent.length) {
      var cell = 'padding:8px 4px;border-bottom:1px solid #e5e7eb;vertical-align:top;font-size:13px;line-height:1.35;';
      var num = cell + 'text-align:right;white-space:nowrap;';
      var rows = recent.map(function (v) {
        return '<tr><td style="' + cell + 'overflow-wrap:anywhere;word-break:break-word;">' +
          link_(videoUrl_(v.id),v.title) + '<div style="color:#4b5563;font-size:12px;margin-top:3px;">' +
          esc_(campaignText_(v)) + '</div></td>' +
          '<td style="' + num + '">' + fmt_(v.views) + '</td>' +
          '<td style="' + num + '">' + fmt_(v.likes) + '</td>' +
          '<td style="' + num + '">' + delta_(v.delta) + '</td></tr>';
      }).join('');
      var table = '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;table-layout:fixed;">' +
        '<tr style="background:#f3f4f6;"><th style="' + cell + 'text-align:left;">Clip</th>' +
        '<th width="62" style="' + num + '">Views</th><th width="48" style="' + num + '">Likes</th>' +
        '<th width="54" style="' + num + '">Change</th></tr>' + rows + '</table>';
      doc.raw(table,recent.map(function (v) {
        return v.title + ' | ' + fmt_(v.views) + ' views | ' + fmt_(v.likes) + ' likes | ' +
          delta_(v.delta) + ' | ' + campaignText_(v);
      }).join('\n'));
    } else {
      doc.p('No public clips to list.');
    }

    doc.h('Campaign overview');
    var lacy = data.videos.filter(function (v) { return v.format === 'Lacy'; });
    var tyr = data.videos.filter(function (v) { return v.format === 'Tyr'; });
    var lacyReached = lacy.filter(function (v) { return v.views >= 500; }).length;
    var tyrReached = tyr.filter(function (v) { return v.views >= 2000; });
    var tyrTotal = tyrReached.reduce(function (s,v) { return s+tyrEstimate_(v); },0);
    doc.raw('<ul style="padding-left:22px;margin:8px 0;font-size:15px;line-height:1.5;">' +
      '<li style="margin:5px 0;">' + link_(CC.CAMPAIGNS.Lacy,'Lacy pool') + ': ' +
      esc_(lacyReached + ' of ' + lacy.length + ' YouTube clips reached 500 views. Closes Jan 21, 2027.') + '</li>' +
      '<li style="margin:5px 0;">' + link_(CC.CAMPAIGNS.Tyr,'Tyr') + ': ' +
      esc_(tyrReached.length + ' of ' + tyr.length + ' YouTube clips reached 2,000 views. Estimated ' + money_(tyrTotal) +
        ' before approval and campaign filters.') + '</li>' +
      '<li style="margin:5px 0;">' + link_(CC.CAMPAIGNS.YourRAGE,'YourRAGE pool') + ': ' +
      esc_(fmt_(yourRageTotal_(data)) + ' / 250,000 views on potentially eligible YouTube clips.') + '</li></ul>',
      'Lacy pool: ' + lacyReached + ' of ' + lacy.length + ' YouTube clips reached 500 views.\n' +
      'Tyr: ' + tyrReached.length + ' of ' + tyr.length + ' reached 2,000 views. Estimated ' + money_(tyrTotal) + '.\n' +
      'YourRAGE pool: ' + fmt_(yourRageTotal_(data)) + ' / 250,000 views.');
    doc.p('Campaign figures are estimates based on YouTube views. Content Rewards decides which submitted views are paid.');

    var y = analytics || {views:data.views,label:'Lifetime channel views (YouTube Analytics unavailable; this is not a 90-day Shorts count)'};
    doc.p('YouTube Partner Program: ' + y.label + ': ' + fmt_(y.views) +
      '. Fan funding: 500 subscribers, 3 public uploads in 90 days and 3,000,000 Shorts views. Ad revenue: 1,000 subscribers and ' +
      fmt_(yppThreshold_()) + ' Shorts views in 90 days.' +
      (yppThreshold_() === 10000000 ? ' From Feb 1, 2027, new creators need 20,000,000 Shorts views for ad revenue.' : ''));
  } else {
    doc.p('YouTube statistics are unavailable for this report. Previous saved statistics have been kept.');
  }

  if (shown.length) {
    doc.h('Milestone details');
    var crNeeded = false;
    var lowerNeeded = false;
    var adsNeeded = false;
    shown.forEach(function (m) {
      doc.raw('<div style="margin:10px 0;font-size:15px;line-height:1.5;"><strong>' + esc_(m.name) +
        '</strong><br>' + esc_(m.detail) + '<br>' +
        link_(m.link,'Open details') +
        (m.collect && collections.length > 1 ? '<br>' + esc_(m.collect) : '') + '</div>',
        m.name + '\n' + m.detail + '\n' + m.link);
      if (m.kind === 'ypp_lower') lowerNeeded = true;
      else if (m.kind === 'ypp_ads') adsNeeded = true;
      else crNeeded = true;
    });
    if (crNeeded && !collections.length) {
      doc.h('How to collect Content Rewards money');
      doc.p('Only withdraw when Content Rewards shows an approved balance.');
      doc.ol(crSteps_());
    }
    if (adsNeeded || lowerNeeded) {
      doc.h('How to collect YouTube money');
      doc.ol(yppSteps_(!adsNeeded));
      doc.button(CC.STUDIO,'Open YouTube Studio Earn');
    } else if (shown.some(function (m) { return m.kind === 'growth'; })) {
      doc.h('How to collect YouTube money');
      doc.p('Growth milestones are not cash. When YouTube Studio > Earn shows that the channel is eligible:');
      doc.ol(yppSteps_(false));
    }
  }

  doc.h('Content Rewards emails');
  if (cr === null) {
    doc.p('Could not read Content Rewards emails for this report.');
  } else if (!cr.length) {
    doc.p('No Content Rewards emails in the last 2 days.');
  } else {
    doc.ul(cr.slice(0,15).map(function (m) { return stamp_(m.date) + ' — ' + m.subject; }));
    if (cr.length > 15) doc.p('And ' + (cr.length-15) + ' more. Search Gmail for from:contentrewards.');
  }
  doc.raw('<p style="font-size:15px;line-height:1.8;">' +
    link_(CC.EARNINGS,'Content Rewards earnings') + ' · ' +
    link_(CC.YT,'YouTube') + ' · ' + link_(CC.IG,'Instagram @clutchclipsgaming1') +
    '</p>','Content Rewards earnings: ' + CC.EARNINGS + '\nYouTube: ' + CC.YT + '\nInstagram: ' + CC.IG);

  var weekday = Utilities.formatDate(new Date(now),CC.TZ,'u');
  var monday = String(weekday) === '1';
  if (monday) {
    if (data) appendWeekly_(doc,data,clips,history);
    else {
      doc.h('Weekly summary');
      doc.p('Weekly summary is unavailable because YouTube statistics could not be read.');
    }
  }

  doc.h('What\'s next');
  var next = [];
  if (data) {
    var newest = data.videos.length ? data.videos[0].published : 0;
    if (!newest || now-newest > 2*CC.DAY) next.push('No public clip was posted in the last 2 days. Check that posting or scheduled videos are still running.');
    else next.push('Keep publishing about 3 transformed Shorts a day at US/UK evening times.');
    var close = data.videos.filter(function (v) {
      return (v.format === 'Lacy' && v.views < 500 && v.views >= 250 && !(CC.KNOWN[v.id] || {}).ineligible) ||
        (v.format === 'Tyr' && v.views < 2000 && v.views >= 1000);
    });
    if (close.length) next.push(close.length + ' clip(s) are partway to the next campaign threshold. No action is needed unless you want to review them.');
  }
  if (day_(now) <= '2027-01-21') {
    next.push('Submit new campaign clips to Content Rewards within 30 minutes of posting, and keep campaign posts public.');
  } else {
    next.push('Check which Content Rewards campaigns are still active before posting new campaign clips.');
  }
  next.push('No credit cards, no bought views, and use one payout route to your bank in Japan.');
  doc.ul(next);

  var oldErrors = [];
  try { oldErrors = readData_('ERRORS',[]); } catch (e) { oldErrors = ['Could not read saved error log.']; }
  var allErrors = unique_(oldErrors.concat(errors));
  if (allErrors.length) {
    doc.h('Report issues');
    doc.ul(allErrors.slice(-8));
  }

  var subject;
  if (collections.length && actions.length) subject = 'Clutch Clips: ACTION NEEDED — collect money';
  else if (collections.length) subject = 'Clutch Clips: MILESTONE — collect money';
  else if (actions.length) subject = 'Clutch Clips: ACTION NEEDED';
  else if (shown.length) subject = 'Clutch Clips: MILESTONE — ' + shortDay_(now);
  else if (!data) subject = 'Clutch Clips ' + shortDay_(now) + ': no action needed · stats unavailable';
  else if (previous) subject = 'Clutch Clips ' + shortDay_(now) + ': no action needed · ' + fmt_(gain) + ' views';
  else subject = 'Clutch Clips ' + shortDay_(now) + ': no action needed · ' + fmt_(data.views) + ' total views';

  // If sending fails, retain snapshots and pending milestones for the next attempt.
  deliver_(subject,doc);

  props_().setProperty('LAST_DAILY_DAY',day_(now));
  state.pending = remaining;
  writeData_('MILESTONES',state);
  if (data) {
    var snap = snapshot_(data,previous);
    writeData_('DAILY_SNAPSHOT',snap);
    writeData_('HISTORY',saveHistory_(history,snap));
  }
  writeData_('ERRORS',[]);
  if (allErrors.length) props_().setProperty('LAST_ERROR_DAY',day_(now));
  return true;
}

function status_(doc,text,highlight) {
  doc.raw('<div style="font-size:17px;font-weight:bold;line-height:1.4;margin:0 0 12px;overflow-wrap:anywhere;color:' +
    (highlight ? '#166534' : '#111827') + ';">' + esc_(text) + '</div>',text);
}

/* ---------- Weekly section ---------- */

function appendWeekly_(doc,data,ignored,history) {
  doc.h('Weekly summary');
  var base = weeklyBase_(history);
  var newVideos = data.videos.filter(function (v) { return v.published >= Date.now()-7*CC.DAY; });
  doc.p('Public clips posted in the last 7 days: ' + fmt_(newVideos.length) + '.');
  if (!base) {
    doc.p('Weekly tracking starts with today\'s saved report. Future Monday reports will compare saved weekly statistics.');
  } else {
    doc.p('From ' + stamp_(base.time) + ' to ' + stamp_(data.time) + ': ' +
      delta_(data.views-base.views) + ' views · ' +
      (data.subs !== null && base.subs !== null ? delta_(data.subs-base.subs) : '—') +
      ' subscribers · ' + delta_(data.count-base.count) + ' videos.');
  }

  var clips = withDeltas_(data,base);
  var groups = {};
  ['Lacy','Tyr','YourRAGE','TrollHeim','Other'].forEach(function (f) {
    groups[f] = {name:f,count:0,views:0};
  });
  var comparable = [];
  clips.forEach(function (v) {
    var value = base ? v.delta : v.views;
    if (value === null) return;
    var g = groups[v.format] || groups.Other;
    g.count++;
    g.views += value;
    comparable.push({v:v,value:value});
  });
  var ranked = Object.keys(groups).map(function (k) {
    var g=groups[k];
    g.avg=g.count ? g.views/g.count : 0;
    return g;
  }).filter(function (g) { return g.count > 0; })
    .sort(function (a,b) { return b.avg-a.avg; });

  if (ranked.length) {
    doc.p(base ? 'Formats by views gained during this period:' : 'Formats by lifetime views (initial comparison):');
    doc.ul(ranked.map(function (g) {
      return g.name + ': ' + fmt_(g.views) + ' views across ' + g.count +
        ' clip(s), average ' + fmt_(g.avg) + ' per clip';
    }));
    if (ranked.length > 1) {
      var best=ranked[0], worst=ranked[ranked.length-1];
      if (best.avg === worst.avg) {
        doc.p('All formats averaged the same views in this period.');
      } else {
        doc.p('Best format: ' + best.name + '. Weakest format: ' + worst.name + '.');
        doc.ul([
          'Make more ' + best.name + ' clips next week, starting with the strongest reaction or punchline in the first 1–2 seconds.',
          'Reduce ' + worst.name + ' to a small number of test clips and try a stronger hook. Keep a paid campaign clip only if its campaign is still active.',
          'Use big captions and show the streamer\'s face clearly.'
        ]);
      }
    } else {
      doc.p('Only one format has comparable data. Keep testing different hooks while tracking results.');
    }
    comparable.sort(function (a,b) { return b.value-a.value; });
    var top=comparable[0];
    if (top) doc.p('Best clip for this comparison: ' + top.v.title + ' (' + fmt_(top.value) + ' views).');
  } else {
    doc.p('Not enough clip data to compare formats yet.');
  }
}

/* ---------- Error handling ---------- */

function unique_(arr) {
  var seen={};
  return arr.filter(function (x) {
    if (seen[x]) return false;
    seen[x]=true;
    return true;
  });
}

function recordErrors_(errors) {
  if (!errors || !errors.length) return;
  try {
    var old=[];
    try { old=readData_('ERRORS',[]); } catch(e) {}
    var merged=unique_(old.concat(errors.map(function (e) { return String(e).slice(0,500); }))).slice(-10);
    writeData_('ERRORS',merged);
  } catch(e) {
    Logger.log('Could not save errors: ' + err_(e) + ' | ' + errors.join(' | '));
  }
}

/** Separate error email only if the daily report or setup itself fails; at most once per day. */
function sendErrorSummary_(errors) {
  try {
    var p=props_();
    var today=day_(Date.now());
    if (p.getProperty('LAST_ERROR_DAY') === today || p.getProperty('LAST_DAILY_DAY') === today) return;
    var doc=makeDoc_();
    status_(doc,'Action required: Yes — check the Clutch Clips reporting script',false);
    status_(doc,'Milestone: None today',false);
    status_(doc,'Money to collect: No',false);
    doc.p('The daily report could not be sent. Saved milestones will be included in the next successful daily report.');
    doc.ul(unique_(errors));
    doc.ol([
      'Open script.google.com with clipitup2655@gmail.com.',
      'Open the Clutch Clips Reports project and check Executions.',
      'If permissions or services are missing, follow the installation instructions and run setup again.',
      'If this is a temporary quota or Google service error, wait for the next scheduled daily report.'
    ]);
    // Avoid relying on MailApp quota lookup if it was itself the problem.
    sendMail_('Clutch Clips: ACTION NEEDED — report error', doc.text.join('\n'),
      '<div style="max-width:640px;padding:16px;font-family:Arial,Helvetica,sans-serif;">' + doc.html.join('') + '</div>');
    p.setProperty('LAST_ERROR_DAY',today);
  } catch(e) {
    Logger.log('Could not send error summary: ' + err_(e));
  }
}


/* ---------- Content Rewards submission alerts (manual submission only) ---------- */

var SUBMIT = {
  FEED: 'https://raw.githubusercontent.com/clutchclipsgaming/autoclip/main/state/uploads.jsonl',
  HELPER: 'https://clutchclipsgaming.github.io/autoclip/submit.html',
  WINDOW: 30 * 60 * 1000,
  STEPS: [
    'Tap the big button to copy the video link and open the campaign.',
    'Tap Submit clip (if asked, sign in with Google: clipitup2655@gmail.com), then long-press the link box and tap Paste to paste the YouTube link above.',
    'Tick the requirements checkbox and tap Submit clip.'
  ]
};

function submitPending_() {
  var now = Date.now();
  var res = UrlFetchApp.fetch(SUBMIT.FEED + '?t=' + now, {
    muteHttpExceptions:true,
    headers:{'Cache-Control':'no-cache'}
  });
  if (res.getResponseCode() !== 200) throw new Error('Upload log returned HTTP ' + res.getResponseCode());
  var out = [], seen = {};
  res.getContentText().split(/\r?\n/).forEach(function (line) {
    if (!line.trim()) return;
    var r;
    try { r = JSON.parse(line); } catch (e) { return; }
    if (!r || !r.campaign || typeof r.campaign !== 'object') return;
    var id = String(r.video_id || '');
    var c = r.campaign;
    var url = String(c.url || '');
    if (!/^[A-Za-z0-9_-]+$/.test(id) || seen[id]) return;
    if (!/^https:\/\/contentrewards\.com\/[^\s<>"']+$/.test(url)) return;
    if (r.submitted_to_campaign || (CC.KNOWN[id] && (CC.KNOWN[id].submitted || CC.KNOWN[id].ineligible))) return;
    if (r.privacy !== 'public' && r.privacy !== 'unknown') return;
    var at = Date.parse(r.uploaded_at || '');
    if (!isFinite(at) || now < at || now - at >= SUBMIT.WINDOW) return;
    if (c.ends && Utilities.formatDate(new Date(now), 'UTC', 'yyyy-MM-dd') > c.ends) return;
    seen[id] = true;
    out.push({id:id, url:'https://youtube.com/shorts/' + id, title:String(r.title || 'New clip'),
              campaign:String(c.name || 'Content Rewards'), campaignUrl:url,
              at:at, deadline:at + SUBMIT.WINDOW, run:String(r.run_id || '')});
  });
  return out;
}

function submitGroups_(clips) {
  var groups = [], byUrl = {};
  clips.forEach(function (c) {
    var g = byUrl[c.campaignUrl];
    if (!g) {
      g = byUrl[c.campaignUrl] = {name:c.campaign, url:c.campaignUrl, clips:[]};
      groups.push(g);
    }
    g.clips.push(c);
  });
  groups.forEach(function (g) {
    g.videos = g.clips.map(function (c) { return c.url; });
    g.helper = SUBMIT.HELPER + '?' + g.videos.map(function (v) {
      return 'v=' + encodeURIComponent(v);
    }).join('&') + '&c=' + encodeURIComponent(g.url);
  });
  return groups;
}

function submitDocument_(clips, doc) {
  doc = doc || makeDoc_();
  clips = clips.slice().sort(function (a,b) { return a.deadline - b.deadline; });
  submitGroups_(clips).forEach(function (g) {
    var plainLinks = g.videos.join('\n');
    var htmlLinks = g.videos.map(function (v) {
      return '<div style="font-size:18px;line-height:1.5;overflow-wrap:anywhere;">' + esc_(v) + '</div>';
    }).join('');
    var label = g.videos.length > 1 ? 'Copy links &amp; open campaign' : 'Copy link &amp; open campaign';
    var textLabel = g.videos.length > 1 ? 'Copy links & open campaign' : 'Copy link & open campaign';
    var deadlines = g.clips.map(function (c) {
      var t = Utilities.formatDate(new Date(c.deadline), CC.TZ, 'HH:mm:ss') + ' JST';
      return g.clips.length > 1 ? c.url.split('/').pop() + ': submit before ' + t : 'Submit before ' + t;
    });
    doc.raw(htmlLinks + '<div style="margin:8px 0 0;font-weight:bold;">' + esc_(g.name) + '</div>' + '<p style="margin:16px 0;"><a href="' + esc_(g.helper) +
      '" style="display:block;background:#1558d6;color:#ffffff;padding:18px 16px;border-radius:10px;' +
      'text-align:center;text-decoration:none;font-size:22px;font-weight:bold;">' + label + '</a></p>' +
      '<p style="font-size:16px;">' + deadlines.map(esc_).join('<br>') +
      '' + '</p>',
      plainLinks + '\n' + g.name + '\n\n' + textLabel + ': ' + g.helper + '\n' + deadlines.join('\n') + '\n');
  });
  doc.ol(SUBMIT.STEPS);
  return doc;
}

function submitAlertState_() {
  var raw = props_().getProperty('SUBMIT_ALERTED');
  return raw ? JSON.parse(raw) : {videos:{}, runs:{}};
}

/** Every 5 minutes. One email for all newly published qualifying clips. */
function submitAlerts() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) {
    Logger.log('Another run is in progress; the next submit alert check will retry.');
    return false;
  }
  try {
    var now = Date.now();
    var state = submitAlertState_();
    // Only clips less than 30 minutes old can trigger an alert; prune older tracking data.
    ['videos','runs'].forEach(function (kind) {
      Object.keys(state[kind]).forEach(function (k) {
        if (now - state[kind][k] > 2 * CC.DAY) delete state[kind][k];
      });
    });
    var clips = submitPending_().filter(function (c) {
      return !state.videos[c.id] && !(c.run && state.runs[c.run]);
    });
    if (!clips.length) return false;
    clips.sort(function (a,b) { return a.deadline - b.deadline; });
    var doc = submitDocument_(clips);
    var subject = '⏱ Submit now: ' + clips.length + (clips.length === 1 ? ' clip' : ' clips') +
      ' before ' + Utilities.formatDate(new Date(clips[0].deadline), CC.TZ, 'HH:mm') + ' JST';
    var text = doc.text.join('\n');
    var html = '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
      '</head><body style="max-width:640px;margin:0 auto;padding:16px;font-family:Arial,Helvetica,sans-serif;color:#111827;">' +
      doc.html.join('') + '</body></html>';
    var to = CC.FALLBACK_EMAIL;
    try {
      GmailApp.sendEmail(to, subject, text, {htmlBody:html, name:'Clutch Clips Gaming'});
    } catch (e) {
      if (!permissionError_(e)) throw e;
      sendRestMail_(to, subject, text, html);
    }
    clips.forEach(function (c) {
      state.videos[c.id] = now;
      if (c.run) state.runs[c.run] = now;
    });
    props_().setProperty('SUBMIT_ALERTED', JSON.stringify(state));
    return true;
  } finally {
    lock.releaseLock();
  }
}

/** Run once in the editor. Safe to rerun; leaves daily and milestone triggers unchanged. */
function installSubmitTrigger() {
  var lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    var found = false;
    ScriptApp.getProjectTriggers().forEach(function (t) {
      if (t.getHandlerFunction() === 'submitAlerts') {
        if (found) ScriptApp.deleteTrigger(t);
        else found = true;
      }
    });
    if (!found) ScriptApp.newTrigger('submitAlerts').timeBased().everyMinutes(5).create();
    Logger.log('Submit alerts run every 5 minutes.');
    return true;
  } finally {
    lock.releaseLock();
  }
}

/* ---------- Autopilot health (written by autoclip/supervisor.py) ---------- */
function fetchRepoJson_(path) {
  var res = UrlFetchApp.fetch('https://raw.githubusercontent.com/clutchclipsgaming/autoclip/main/' + path + '?t=' + Date.now(), {
    muteHttpExceptions:true,
    headers:{'Cache-Control':'no-cache'}
  });
  if (res.getResponseCode() !== 200) return null;
  return JSON.parse(res.getContentText());
}

/* ---------- Dashboard and owner feedback buttons ---------- */

function feedbackToken_() {
  var p = props_();
  var t = p.getProperty('FEEDBACK_TOKEN');
  if (!t) {
    t = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, '');
    p.setProperty('FEEDBACK_TOKEN', t);
  }
  return t;
}

/** Run once after deploying the web app. Logs the web app URL and the feedback token for setup. */
function feedbackSetup() {
  var t = feedbackToken_();
  var url = '';
  url = PropertiesService.getScriptProperties().getProperty('WEBAPP_URL') || 'https://script.google.com/macros/s/AKfycbxKbmHilFuyNuG4juhhJyiieD486gtlv8OVgeK3mTXBXUE4ltnQgKwop-op99sEACkgjw/exec';
  if (!url) { try { url = ScriptApp.getService().getUrl() || ''; } catch (e) { url = ''; } }
  Logger.log('FEEDBACK_TOKEN=' + t);
  Logger.log('FEEDBACK_URL=' + (url || '(deploy the web app first, then run feedbackSetup again)'));
  return {url:url, token:t};
}

function tokenOk_(t) {
  var want = props_().getProperty('FEEDBACK_TOKEN') || '';
  t = String(t || '');
  if (!want || t.length !== want.length) return false;
  var diff = 0;
  for (var i = 0; i < want.length; i++) diff |= want.charCodeAt(i) ^ t.charCodeAt(i);
  return diff === 0;
}

function feedbackHistory_() {
  try { return JSON.parse(props_().getProperty('FEEDBACK_HISTORY') || '[]'); } catch (e) { return []; }
}

function page_(title, body) {
  var html = '<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>' + esc_(title) + '</title></head><body style="font-family:Arial,sans-serif;background:#0d0d14;color:#fff;' +
    'text-align:center;padding:40px 18px;"><div style="font-size:26px;font-weight:bold;margin-bottom:14px;">' + esc_(title) +
    '</div><div style="font-size:18px;line-height:1.5;">' + esc_(body) + '</div></body></html>';
  return HtmlService.createHtmlOutput(html).addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function doGet(e) {
  var p = (e && e.parameter) || {};
  if (!tokenOk_(p.t)) return page_('Link not valid', 'Please use the buttons in the daily Clutch Clips email.');
  if (p.action === 'feedback') {
    return ContentService.createTextOutput(JSON.stringify({items:feedbackHistory_()}))
      .setMimeType(ContentService.MimeType.JSON);
  }
  var fb = String(p.fb || '');
  if (['good','bad','stuck'].indexOf(fb) < 0) return page_('Nothing to record', 'Please use the buttons in the daily email.');
  var lock = LockService.getScriptLock();
  try { lock.waitLock(10000); } catch (err) {}
  try {
    var h = feedbackHistory_();
    h.push({fb:fb, ts:new Date().toISOString()});
    h = h.slice(-30);
    props_().setProperty('FEEDBACK_HISTORY', JSON.stringify(h));
  } finally {
    try { lock.releaseLock(); } catch (err2) {}
  }
  var label = fb === 'good' ? 'Doing good' : (fb === 'bad' ? 'Not good' : 'Stuck');
  return page_('Got it - ' + label, 'The autopilot will adjust on its next run. You can close this page.');
}

function closestSnap_(history, target) {
  var best = null;
  (history || []).forEach(function (h) {
    if (!best || Math.abs(h.time - target) < Math.abs(best.time - target)) best = h;
  });
  return best;
}

function dashCell_(label, value, sub) {
  return '<td style="width:50%;padding:10px;border:1px solid #e5e7eb;vertical-align:top;background:#ffffff;">' +
    '<div style="font-size:12px;color:#6b7280;">' + esc_(label) + '</div>' +
    '<div style="font-size:20px;font-weight:bold;color:#111827;overflow-wrap:anywhere;">' + value + '</div>' +
    (sub ? '<div style="font-size:12px;color:#374151;">' + esc_(sub) + '</div>' : '') + '</td>';
}

function fbButton_(url, label, bg) {
  return '<a href="' + esc_(url) + '" style="display:block;background:' + bg + ';color:#ffffff;text-decoration:none;' +
    'font-size:18px;font-weight:bold;padding:14px 10px;margin:8px 0;border-radius:10px;text-align:center;">' + label + '</a>';
}

function appendDashboard_(doc, data, previous, history, analytics, health, collections, gain) {
  var now = Date.now();
  var rows = [], text = ['Dashboard'];
  var today = data && previous ? Math.max(0, data.views - previous.views) : (gain !== null && gain !== undefined ? gain : null);
  var s7 = closestSnap_(history, now - 7 * CC.DAY);
  var s14 = closestSnap_(history, now - 14 * CC.DAY);
  var last7 = data && s7 && s7.time < now - 3 * CC.DAY ? Math.max(0, data.views - s7.views) : null;
  var prev7 = s7 && s14 && s14.time < s7.time - 3 * CC.DAY ? Math.max(0, s7.views - s14.views) : null;
  var arrow = '';
  if (last7 !== null && prev7 !== null) arrow = last7 > prev7 ? ' \u25B2' : (last7 < prev7 ? ' \u25BC' : ' \u25B6');
  var subs = data ? data.subs : null;
  var subsDelta = data && previous && data.subs !== null && previous.subs !== null ? data.subs - previous.subs : null;
  var week = data ? data.videos.filter(function (v) { return v.published >= now - 7 * CC.DAY; }) : [];
  var best = null;
  week.forEach(function (v) { if (!best || v.views > best.views) best = v; });
  var money = collections && collections.length ? 'Ready to collect' : 'Nothing to collect yet';
  var healthTxt = health && health.status ? String(health.status) : 'not reported yet';

  rows.push('<tr>' + dashCell_('Views today', today === null ? '\u2014' : fmt_(today)) +
    dashCell_('Views last 7 days' + arrow, last7 === null ? '\u2014' : fmt_(last7),
      prev7 !== null ? 'previous 7 days: ' + fmt_(prev7) : '') + '</tr>');
  rows.push('<tr>' + dashCell_('Subscribers', subs === null ? '\u2014' : fmt_(subs),
      subsDelta !== null ? (subsDelta >= 0 ? '+' : '') + subsDelta + ' since last report' : '') +
    dashCell_('Uploads this week', fmt_(week.length)) + '</tr>');
  var bestHtml = best ? '<a href="https://youtube.com/watch?v=' + encodeURIComponent(best.id) +
    '" style="color:#174ea6;">' + esc_(best.title) + '</a> (' + fmt_(best.views) + ' views)' : '\u2014';
  rows.push('<tr>' + dashCell_('Campaign money', esc_(money)) +
    '<td style="width:50%;padding:10px;border:1px solid #e5e7eb;vertical-align:top;">' +
    '<div style="font-size:12px;color:#6b7280;">Best video this week</div>' +
    '<div style="font-size:15px;font-weight:bold;overflow-wrap:anywhere;">' + bestHtml + '</div></td></tr>');

  var shorts90 = analytics && analytics.views !== undefined ? analytics.views : null;
  var subPct = subs !== null ? Math.min(100, Math.round(subs / 500 * 100)) : null;
  var viewPct = shorts90 !== null ? Math.min(100, Math.round(shorts90 / 3000000 * 100)) : null;
  function bar_(pct) {
    if (pct === null) return '';
    return '<div style="background:#e5e7eb;border-radius:6px;height:10px;margin-top:4px;"><div style="background:#16a34a;height:10px;border-radius:6px;width:' + pct + '%;"></div></div>';
  }
  var ypp = '<div style="font-size:13px;color:#374151;">Subscribers: ' + (subs === null ? '\u2014' : fmt_(subs)) + ' / 500' +
    (subPct !== null ? ' (' + subPct + '%)' : '') + '</div>' + bar_(subPct) +
    '<div style="font-size:13px;color:#374151;margin-top:6px;">Shorts views (90 days): ' +
    (shorts90 === null ? '\u2014' : fmt_(shorts90)) + ' / 3,000,000' + (viewPct !== null ? ' (' + viewPct + '%)' : '') + '</div>' + bar_(viewPct);
  rows.push('<tr>' + dashCell_('Autopilot health', esc_(healthTxt)) +
    '<td style="width:50%;padding:10px;border:1px solid #e5e7eb;vertical-align:top;">' +
    '<div style="font-size:12px;color:#6b7280;">Progress to fan funding (YPP)</div>' + ypp + '</td></tr>');

  var html = '<div style="margin:6px 0 14px;"><div style="font-size:18px;font-weight:bold;margin:0 0 6px;color:#111827;">Dashboard</div>' +
    '<table role="presentation" style="width:100%;border-collapse:collapse;table-layout:fixed;">' + rows.join('') + '</table>';
  text.push('Views today: ' + (today === null ? '-' : today) + ' | Views last 7 days: ' + (last7 === null ? '-' : last7) +
    ' | Subscribers: ' + (subs === null ? '-' : subs) + ' | Uploads this week: ' + week.length);

  if (health && health.last_feedback) {
    html += '<div style="font-size:15px;margin:10px 0 2px;color:#111827;">' + esc_(health.last_feedback) + '</div>';
    text.push(health.last_feedback);
  }
  if (health && health.trying_now) {
    html += '<div style="font-size:15px;margin:2px 0 8px;color:#111827;">' + esc_(health.trying_now) + '</div>';
    text.push(health.trying_now);
  }
  var url = '';
  url = PropertiesService.getScriptProperties().getProperty('WEBAPP_URL') || 'https://script.google.com/macros/s/AKfycbxKbmHilFuyNuG4juhhJyiieD486gtlv8OVgeK3mTXBXUE4ltnQgKwop-op99sEACkgjw/exec';
  if (!url) { try { url = ScriptApp.getService().getUrl() || ''; } catch (e) { url = ''; } }
  if (url) {
    var t = encodeURIComponent(feedbackToken_());
    var base = url + (url.indexOf('?') >= 0 ? '&' : '?');
    html += '<div style="font-size:14px;margin:10px 0 2px;color:#374151;">How is it going? Tap one:</div>' +
      fbButton_(base + 'fb=good&t=' + t, '\uD83D\uDC4D Doing good', '#16a34a') +
      fbButton_(base + 'fb=bad&t=' + t, '\uD83D\uDC4E Not good', '#d97706') +
      fbButton_(base + 'fb=stuck&t=' + t, '\uD83C\uDD98 Stuck', '#dc2626');
  }
  html += '</div>';
  doc.raw(html, text.join('\n'));
}
