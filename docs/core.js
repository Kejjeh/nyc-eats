/* nyc-eats — the page's pure logic, with no DOM in it.
 *
 * Kept apart from app.js so tests/test_site_core.py can run every function here
 * under plain `node`, the way the nyc-restaurants and omakase dashboards test
 * theirs. Loaded by index.html before app.js; exposes one global, EATS.
 */
'use strict';

(function (root) {
  /** Fold diacritics + case so "Café" and "cafe" compare equal (copied from nyc-restaurants). */
  const fold = (s) =>
    (s == null ? '' : String(s))
      .normalize('NFD')
      .replace(/[̀-ͯ]/g, '')
      .replace(/[‘’ʼ′]/g, "'")
      .replace(/[–—‒−]/g, '-')
      .replace(/[“”]/g, '"')
      .toLowerCase();

  /* No base URL on purpose: with one, a bare "www.x.com" resolves relative to this
     page and passes as http (nyc-restaurants venues.js explains the bug it caused). */
  const isHttpURL = (u) => {
    if (!u) return false;
    try { return /^https?:$/.test(new URL(u).protocol); } catch { return false; }
  };

  const WEEK = 7 * 1440;

  /* Is a place open at (day, minute-of-day)? `hours` is Google's periods as
     [openDay, openH, openM, closeDay, closeH, closeM], day 0 = Sunday.
     Returns null when the hours are unknown: unknown is not "closed". */
  function isOpenAt(hours, day, minute) {
    if (!Array.isArray(hours) || !hours.length) return null;
    const t = day * 1440 + minute;
    for (const p of hours) {
      if (p[3] == null) return true; // a period with no close is open around the clock
      const o = p[0] * 1440 + p[1] * 60 + p[2];
      let c = p[3] * 1440 + p[4] * 60 + p[5];
      if (c <= o) c += WEEK; // runs past Saturday midnight into Sunday
      if ((t >= o && t < c) || (t + WEEK >= o && t + WEEK < c)) return true;
    }
    return false;
  }

  /* Day and minute in New York, whatever time zone the phone is in. */
  const DAYS = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  function nycNow(date) {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(date || new Date());
    const get = (t) => parts.find((p) => p.type === t).value;
    return { day: DAYS[get('weekday')], minute: Number(get('hour')) * 60 + Number(get('minute')) };
  }

  /* The guide's score: the rating shrunk toward the mean by `prior` reviews of doubt
     (m = 150, nyc-restaurants' GOOGLE_PRIOR). Null when there is no rating. */
  function weightedRating(rating, reviews, prior, mean) {
    if (rating == null) return null;
    const n = reviews || 0;
    return (rating * n + mean * prior) / (n + prior);
  }

  /* Miles between two points (haversine). */
  function distanceMi(lat1, lng1, lat2, lng2) {
    if ([lat1, lng1, lat2, lng2].some((v) => v == null)) return null;
    const R = 3958.8, rad = Math.PI / 180;
    const dLat = (lat2 - lat1) * rad, dLng = (lng2 - lng1) * rad;
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLng / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(a));
  }

  const priceLabel = (level) => (level == null ? null : level === 0 ? 'Free' : '$'.repeat(level));

  /* Search links only. The guide never scrapes a delivery platform (README decision);
     these open the app's own search for the name. */
  function deliveryLinks(name) {
    const q = encodeURIComponent(name || '');
    return [
      { label: 'Uber Eats', url: `https://www.ubereats.com/search?q=${q}` },
      { label: 'DoorDash', url: `https://www.doordash.com/search/store/${q}/` },
      { label: 'Seamless', url: `https://www.seamless.com/search?queryText=${q}` },
    ];
  }

  /* "Michelin ★ 2025" -> "Michelin ★": the award without its year, for grouping. */
  const awardKind = (badge) => String(badge).replace(/\s+\d{4}$/, '');

  /* ---------- Ask: a plain-English question -> the page's own filters ----------
     "Italian, $$, open past 10, near Union Square" becomes cuisine Italian, price $$, open at
     10 PM, near "union square". Everything runs on the page, free. Words it cannot place are
     returned in `ignored` and shown, never silently turned into a text search that empties the list. */

  const ASK_PHRASES = [
    // [pattern, facet key, values]   values may be a function of the vocab
    [/\btasting menus?\b|\bdegustation\b|\bmulti-?course\b/, 'category', ['Tasting menu']],
    [/\bprix[- ]?fixe\b|\bset menu\b/, 'category', ['Prix fixe']],
    [/\bomakase\b|\bchef'?s counter\b|\bkaiseki\b/, 'category', ["Omakase & chef's counter"]],
    [/\bfine dining\b|\bfancy\b|\bspecial occasion\b/, 'category', ['Fine dining']],
    [/\bunusual (?:proteins?|meats?)\b|\bwagyu\b|\bgoat\b|\brabbit\b|\bvenison\b|\bwild game\b|\buni\b|\boctopus\b|\beel\b/,
      'category', ['Unusual proteins']],
    [/\brestaurant week\b/, 'category', ['Restaurant Week']],
    [/\bmichelin[- ]starred\b|\bmichelin stars?\b|\bstarred\b/, 'award', ['Michelin ★', 'Michelin ★★', 'Michelin ★★★']],
    [/\b(?:michelin )?bib(?: gourmands?)?\b/, 'award', ['Bib Gourmand']],
    [/\bmichelin\b/, 'award', (v) => v.awards.filter((a) => /^Michelin/.test(a))],
    [/\b(?:james )?beard (?:awards?(?: winn(?:ers?|ing))?|winners?)\b/, 'award', (v) => v.awards.filter((a) => /^James Beard winner/.test(a))],
    [/\bjames beard\b|\bbeard\b/, 'award', (v) => v.awards.filter((a) => /^James Beard/.test(a))],
    [/\bnyt\b|\bnew york times\b/, 'award', (v) => v.awards.filter((a) => /^NYT/.test(a))],
    [/\bdeliver(?:y|s|ing)?\b/, 'offers', ['Delivery']],
    [/\btake ?out\b|\bto go\b|\bpick ?up\b/, 'offers', ['Takeout']],
    [/\breservations?\b|\breservable\b|\bbook(?:able)?\b/, 'offers', ['Takes reservations']],
    [/\bcheap\b|\binexpensive\b|\bbudget\b|\baffordable\b/, 'price', ['$', '$$']],
    [/\bexpensive\b|\bsplurge\b|\bpricey\b|\bhigh[- ]end\b/, 'price', ['$$$', '$$$$']],
  ];
  const ASK_STOP = new Set(('a an the and or with for in on at to of me my us we i find show give want need '
    + 'some any place places spot spots restaurant restaurants food dinner lunch brunch eat eating good great '
    + 'best top nice really very that is are serves serving which where what who something somewhere '
    + 'tonight today please like i\'m looking what\'s where\'s there there\'s can get takes should go eats has have offers offering does do it they either both also').split(' '));
  /* Words the page takes for filler although they narrow what people mean: said beside the picks. */
  const ASK_UNCHECKED = ['lunch', 'brunch', 'tonight', 'today'];
  /* Words a filter stands in for although it means more: "goat" shows every unusual protein. */
  const ASK_LOOSE = /\b(wagyu|goat|rabbit|venison|wild game|uni|octopus|eel|kaiseki)\b/;
  /* Labels that say far less than the word: most Asian food is under Chinese, Thai or Korean, most places
     open for breakfast are not under Breakfast, and "with my family" is not the cuisine Family. Noodles, soup
     or coffee are on the menu nearly everywhere, and a label at a few. */
  const ASK_LOOSE_LABELS = ['asian', 'european', 'western', 'breakfast', 'family', 'noodle', 'noodles', 'chinese noodle',
    'chinese noodles', 'soup', 'soups', 'salads', 'sandwiches', 'coffee', 'coffees', 'dessert', 'desserts'];
  /* A label that holds others whole: "South American" also means the places listed as Peruvian. */
  const SOUTH_AMERICAN = ['South American', 'Argentinian', 'Brazilian', 'Chilean', 'Colombian', 'Peruvian'];
  const CUISINE_PARTS = {
    'South American': SOUTH_AMERICAN,
    'Latin American': ['Latin American', ...SOUTH_AMERICAN, 'Cuban', 'Mexican', 'Taco', 'Burrito'],
    'Southeast Asian': ['Southeast Asian', 'Burmese', 'Cambodian', 'Filipino', 'Indonesian', 'Malaysian', 'Thai', 'Vietnamese'],
    'Middle Eastern': ['Middle Eastern', 'Egyptian', 'Falafel', 'Israeli', 'Lebanese', 'Persian', 'Shawarma', 'Turkish'],
    'Eastern European': ['Eastern European', 'Czech', 'Polish', 'Romanian', 'Russian', 'Ukrainian'],
    African: ['African', 'Egyptian', 'Ethiopian', 'Moroccan'],
    Caribbean: ['Caribbean', 'Cuban'],
    Vegetarian: ['Vegetarian', 'Vegan'],
    Fusion: ['Fusion', 'Asian Fusion'],
    // Most places known for these are listed as Mexican.
    Taco: ['Taco', 'Mexican'], Burrito: ['Burrito', 'Taco', 'Mexican'],
    // The city writes these two ways.
    Hamburger: ['Hamburger', 'Hamburgers'], 'Hot Dog': ['Hot Dog', 'Hotdogs'],
    'Tex Mex': ['Tex Mex', 'Tex-Mex'], 'Tex-Mex': ['Tex Mex', 'Tex-Mex'],
  };
  /* What may stand between "or" and the next thing asked for: "delivers or has takeout". */
  const ASK_LINK = '(?:(?:a|an|the|in|on|at|for|of|with|that|which|it|they|is|are|has|have|does|do|offers?|serves?|takes?|can|also|even|some|any|'
    + 'something|somewhere|places?|spots?|restaurants?|food)\\s+)*';
  const ASK_OR = new RegExp(`(?:^|[\\s,])or\\s+${ASK_LINK}$|/\\s*$`);
  const ASK_OR_ELSE = new RegExp(`^\\s*(?:foods?|places?|spots?|restaurants?)?\\s*,?\\s*or\\s+${ASK_LINK}(?:;|$)`);
  const ASK_ELSE_OR = new RegExp(`;\\s*or\\s+${ASK_LINK}$`);
  const RATINGS = [4.2, 4.3, 4.4, 4.5, 4.6, 4.7];

  /* What people call a neighborhood where the city's name for it differs, or covers only part of it:
     the city's "Williamsburg" is its south edge, and Orchard Street is in its "Chinatown". */
  const HOOD_ALIASES = [
    [["hell's kitchen", 'hells kitchen'], ['Clinton']],
    [['bed-stuy', 'bed stuy', 'bedford-stuyvesant', 'bedford stuyvesant'], ['Bedford', 'Stuyvesant Heights']],
    [['greenwich village'], ['West Village']],
    [['les', 'lower east side'], ['Lower East Side', 'Chinatown']],
    [['williamsburg'], ['Williamsburg', 'East Williamsburg', 'North Side-South Side']],
    [['long island city', 'lic'], ['Queensbridge-Ravenswood-Long Island City', 'Hunters Point-Sunnyside-West Maspeth']],
    [['upper east side', 'ues'], ['Upper East Side-Carnegie Hill', 'Lenox Hill-Roosevelt Island', 'Yorkville']],
    [['upper west side', 'uws'], ['Upper West Side', 'Lincoln Square']],
    [['midtown east'], ['Turtle Bay-East Midtown']],
    [['astoria'], ['Astoria', 'Old Astoria', 'Steinway']],
    [['midtown'], ['Midtown-Midtown South', 'Turtle Bay-East Midtown']],
    [['midtown west', 'theater district', 'theatre district'], ['Midtown-Midtown South', 'Clinton']],
    [['times square', 'koreatown', 'k-town', 'ktown'], ['Midtown-Midtown South']],
    [['noho', 'meatpacking district', 'meatpacking'], ['West Village']],
    [['ditmas park'], ['Flatbush']],
    [['spanish harlem', 'el barrio'], ['East Harlem North', 'East Harlem South']],
    [['arthur avenue', 'arthur ave'], ['Belmont']],
    [['financial district', 'fidi'], ['Battery Park City-Lower Manhattan']],
    [['nolita'], ['SoHo-TriBeCa-Civic Center-Little Italy']],
    [['flatiron'], ['Hudson Yards-Chelsea-Flat Iron-Union Square']],
    [['downtown brooklyn'], ['DUMBO-Vinegar Hill-Downtown Brklyn-Boerum Hill']],
  ];

  /* What people type for a cuisine -> the cuisines the data names. */
  const CUISINE_ALIASES = [
    [['steak', 'steaks'], ['Steakhouse']],
    [['burger', 'burgers'], ['Hamburger', 'Hamburgers']],
    [['bbq'], ['Barbecue', 'Korean barbecue']],
    [['kbbq', 'korean bbq'], ['Korean barbecue']],
    [['izakaya', 'izakayas'], ['Japanese Izakaya']],
    [['wings'], ['Chicken Wings']],
    [['noodles', 'noodle'], ['Chinese Noodle', 'Ramen']],
  ];

  /* Every name a neighborhood answers to -> the neighborhoods it means. The city joins several
     ("SoHo-TriBeCa-...") and splits others ("Bushwick North", "Bushwick South"), so each part counts,
     with and without its compass word, and a name two of them share means both. */
  function hoodNames(neighborhoods) {
    const names = new Map();
    const put = (name, n) => {
      const k = fold(name);
      if (!names.has(k)) names.set(k, []);
      if (!names.get(k).includes(n)) names.get(k).push(n);
    };
    for (const n of neighborhoods) {
      put(n, n);
      if (/^park-cemetery/.test(n)) continue; // "park-cemetery-etc-Queens" is not a name anyone asks for
      for (const part of String(n).split(/-(?=\S)/)) {
        // Shorter pieces are not names: the "Co" of "Co-Op City".
        for (const name of [part, part.replace(/\s*\(.*\)$/, ''), part.replace(/^Central | (?:North|South|East|West)$/g, '')]) {
          if (name.length >= 4) put(name, n);
        }
      }
    }
    for (const [said, hoods] of HOOD_ALIASES) {
      for (const n of hoods) if (neighborhoods.includes(n)) for (const name of said) put(name, n);
    }
    return names;
  }

  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  /* Clock words -> minute of the day. "10" alone means 10 PM (a dinner guide); 1-4 mean after midnight.
     In a question about lunch or brunch ("lunch at 12") 6 to 11 are the morning, the rest the afternoon. */
  function clock(h, m, ampm, daytime) {
    let hour = Number(h) % 12;
    const min = Number(m || 0);
    if (!ampm && daytime) return (hour < (daytime === 'breakfast' ? 4 : 6) ? hour + 12 : hour) * 60 + min;
    if (ampm === 'pm' || (!ampm && hour >= 5)) hour += 12;
    if (ampm === 'am' && Number(h) === 12) hour = 0;
    return hour * 60 + min;
  }

  function parseAsk(text, vocab) {
    const out = { filters: {}, minRating: null, openNow: false, openAt: null, near: null,
                  understood: [], ignored: [],
                  unchecked: [], loose: null, mixed: false, wantRating: null, all: [], either: null };
    // People end a question with "?": it must not hide the word before it ("in Astoria?").
    let s = ' ' + fold(text).replace(/[“”"]/g, ' ').replace(/[!?]+|\.\s*$/g, ' ; ') + ' ';
    const said = s;
    // "Lunch or dinner at 8" is the evening; breakfast has no afternoon.
    const daytime = /\bdinner\b/.test(s) ? null : (/\b(?:lunch|brunch|breakfast)\b/.exec(s) || [null])[0];
    // "Somewhere to go for ramen" is not takeout; "Thai restaurant to go" is.
    s = s.replace(/\b(where|somewhere|places?|spots?|want|like)\s+to go\b/g, '$1')
      .replace(/\b(restaurants?)\s+to go(?=\s+(?:for|to|with)\b)/g, '$1');
    // "Open for lunch" says no hour to check.
    let meal = null;
    s = s.replace(/\bopen (?:for )(lunch|brunch|dinner)\b/, (_, m) => { meal = m; return m; });
    out.loose = (ASK_LOOSE.exec(s) || [])[1] || null;
    /* `gap` is what a matched piece leaves behind. ';' ends a "near ..." place, so that
       "near Union Square past 10 italian" does not look up "union square italian". */
    const take = (re, fn, gap = ' ') => {
      s = s.replace(re, (...m) => { fn(...m); return gap; });
    };
    const add = (key, values) => {
      const vals = (typeof values === 'function' ? values(vocab) : values).filter(Boolean);
      if (!vals.length) return;
      out.filters[key] = [...new Set([...(out.filters[key] || []), ...vals])];
    };

    /* Ratings, prices and times come first: "at 4.5" is a rating, not 4 o'clock, and
       "around 8pm" is a time, not a place to look up. A time may be typed "4.30 pm" or
       "until 4.30", so those get their colon before the rating is read. */
    s = s.replace(/\b(\d{1,2})\.([0-5]\d)(?=\s*(?:am|pm)\b)/g, '$1:$2')
      .replace(/\b(past|after|until|till|open at)\s+(\d{1,2})\.([0-5]\d)(?!\d)/g, '$1 $2:$3')
      // No rating starts with 5 or more, so "at 7.30" can only be a time.
      .replace(/\b(at|by|around)\s+([5-9]|1[0-2])\.([0-5]\d)(?!\d)/g, '$1 $2:$3');
    take(/\b(?:(?:rated|at least|at|above|over)\s+)*(4\.\d)\d*(?!\d*\s*(?:am|pm)\b)\s*\+?(?:\s*(?:stars?|rating|or (?:better|higher|more)|and up)\b)?/, (_, r) => {
      const n = Number(r);
      out.wantRating = n;   // the menu stops at 4.7; the picks keep to what was said
      out.minRating = RATINGS.reduce((best, x) => (x <= n + 1e-9 ? x : best), RATINGS[0]);
    }, ' ; ');
    take(/(^|[\s,/])(\${1,4})\s*(?:-|to)\s*(\${1,4})(?=[\s,;/]|$)/g, (_, sp, from, to) => {
      const [lo, hi] = [from.length, to.length].sort();
      for (let n = lo; n <= hi; n += 1) add('price', ['$'.repeat(n)]);
    }, ' ; ');
    take(/(^|[\s,/])(\${1,4})(?=[\s,;/]|$)/g, (_, sp, d) => add('price', [d]), ' ; ');
    take(/\bopen now\b|\bopen right now\b|\bstill open\b/, () => { out.openNow = true; }, ' ; ');
    take(/\b(?:open )?(?:past|after|until|till|at|around|by)\s+(noon|midnight)\b/,
      (_, word) => { out.openAt = word === 'noon' ? 12 * 60 : 0; }, ' ; ');
    const at = (h, m, ap) => clock(h, m, ap, daytime);
    take(/\b(?:open )?(?:past|after|until|till|at)\s+(\d{1,2})(?::(\d\d))?\s*(am|pm)?\b|\bopen\s+(\d{1,2})(?::(\d\d))?\s*(am|pm)\b/,
      (_, h, m, ap, h2, m2, ap2) => { out.openAt = at(h || h2, m || m2, ap || ap2); }, ' ; ');
    /* "around" and "by" also start an address ("around 8 Spruce St"), so a bare hour counts only
       where the phrase ends. */
    take(/\b(?:open )?(?:around|by)\s+(\d{1,2})(?:(?::(\d\d))?\s*(am|pm)\b|:(\d\d)\b|(?=\s*(?:[,;]|$)|\s+(?:tonight|today|in|near|on|at|for|with|and|or|that|open|rated)\b))/,
      (_, h, m, ap, m2) => { out.openAt = at(h, m || m2, ap); }, ' ; ');
    if (daytime) s = s.replace(/\blate(?= (?:lunch|brunch|breakfast)\b)/g, ' ');   // "late lunch" is not 11 PM
    take(/\b(?:open )?late(?: night)?\b|\blate-night\b/, () => { if (out.openAt == null) out.openAt = 23 * 60; }, ' ; ');
    /* The address lookup knows street addresses, not the visitor: it would answer "me" with some
       other place. The page's Here button does this. What follows ("near me in SoHo") is still read. */
    take(/\b(?:near|close to|around|by)\s+(?:(?:me|us|here)(?=[\s,;]|$)|by(?=\s*(?:[,;]|$))|my\b[^,;]*?(?=,|;|\s+(?:in|open|that|with|rated|under|for|and|serving|which|tonight|today)\b|\s*$))/,
      (said) => { out.ignored.push(said.trim()); }, ' ; ');
    take(/\b(?:near|close to|around|by)\s+([^,;]+?)(?=,|;|\s+(?:open|that|with|rated|under|for|and|serving|which|tonight|today|tomorrow|on (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|\s*$)/,
      (_, place) => { out.near = place.trim() || null; });

    /* From here on every piece is also marked where it stands, for how the pieces are joined. */
    const asked = s;
    let unmarked = s;
    const marks = [];      // { at, end, key, values, said }
    const mark = (re, key, values) => {
      unmarked = unmarked.replace(re, (...m) => {
        const at = m[m.length - 2] + (/^[\s,]/.test(m[0]) ? 1 : 0), end = m[m.length - 2] + m[0].length;
        marks.push({ at, end, key, values, said: asked.slice(at, end) });
        return m[0].slice(0, at - m[m.length - 2]) + '#'.repeat(end - at);
      });
    };
    for (const [phrase, key, values] of ASK_PHRASES) {
      const re = new RegExp(phrase.source, 'g');
      mark(re, key, typeof values === 'function' ? values(vocab) : values);
      take(re, () => add(key, values));
    }

    /* Places and cuisines from the data itself, longest name first so "Upper East Side"
       wins over "East". */
    const names = [];
    for (const b of vocab.boroughs || []) names.push([fold(b), 'borough', [b]]);
    for (const [name, hoods] of hoodNames(vocab.neighborhoods || [])) names.push([name, 'neighborhood', hoods]);
    const cuisines = vocab.cuisines || [];
    for (const c of new Set([...cuisines, ...Object.keys(CUISINE_PARTS)])) {
      const meant = (CUISINE_PARTS[c] || [c]).filter((x) => cuisines.includes(x));
      if (!meant.length) continue;
      names.push([fold(c), 'cuisine', meant]);
      names.push([fold(c) + 's', 'cuisine', meant]); // "steakhouses", "tapas" stays as is
    }
    for (const [said, meant] of CUISINE_ALIASES) {
      const known = meant.filter((c) => (vocab.cuisines || []).includes(c));
      if (known.length) for (const name of said) names.push([name, 'cuisine', known]);
    }
    names.sort((a, b) => b[0].length - a[0].length);
    const foods = [];      // [where in the question, its length, the name], every time one is said
    let left = said;
    const noteFood = (name, re) => {
      left = left.replace(re, (m, before, at) => {
        foods.push([at + before.length, name.length, name]);
        return before + '#'.repeat(name.length);
      });
    };
    for (const [name, key, values] of names) {
      const re = new RegExp(`(^|[\\s,])${escapeRe(name)}(?=[\\s,]|$)`, 'g');
      if (re.test(s)) { mark(re, key, values); s = s.replace(re, ' '); add(key, values); if (key === 'cuisine') noteFood(name, re); }
    }
    /* Each place is filed under one kind of food, so "halal Thai" cannot be answered. "Thai or halal"
       can: every step between two foods has to be an "or", or a comma in a list that ends in one. */
    if (new Set(foods.map((f) => f[2])).size > 1) {
      foods.sort((a, b) => a[0] - b[0]);
      const steps = foods.slice(1).map(([start], i) => said.slice(foods[i][0] + foods[i][1], start).trim());
      out.mixed = !steps.every((t) => /^s?\s*(?:food|places?|spots?|restaurants?)?\s*(?:,|,?\s*or|\/)$/.test(t)) || !steps.some((t) => /or$|\/$/.test(t));
    }

    /* The page's own filters take two offers, kinds of meal or awards as either one. Said with "and", or
       with nothing, both are meant: `all` holds what a pick must have, one of each entry. "Or" between two
       different kinds of thing ("sushi or omakase") is a question the filters cannot answer. */
    marks.sort((a, b) => a.at - b.at);
    const joins = marks.map((m, i) => {
      const between = asked.slice(i ? marks[i - 1].end : 0, m.at);
      return !i ? '' : ASK_OR.test(between) ? 'or' : /^\s*,\s*$/.test(between) ? ',' : 'and';
    });
    for (let i = marks.length - 2; i > 0; i -= 1) if (joins[i] === ',' && joins[i + 1] === 'or') joins[i] = 'or';
    marks.forEach((m, i) => {
      const last = marks[i - 1];
      if (joins[i] === 'or' && last.key !== m.key) out.either = out.either || [last.said, m.said];
      if (joins[i] === 'or' && last.key === m.key && ['category', 'offers', 'award'].includes(m.key)) {
        const open = out.all[out.all.length - 1];
        open.values = [...new Set([...open.values, ...m.values])];
      } else if (['category', 'offers', 'award'].includes(m.key)) out.all.push({ key: m.key, values: m.values });
      // "Harlem or near Union Square", "open now or Michelin": the other half is no filter of these.
      if (m.key !== 'price' && (ASK_ELSE_OR.test(asked.slice(0, m.at)) || ASK_OR_ELSE.test(asked.slice(m.end)))) out.either = out.either || [m.said, null];
    });
    out.all = out.all.filter((x, i) => !out.all.slice(0, i).some((y) => y.key === x.key && String(y.values) === String(x.values)));

    out.loose = out.loose || (foods.find((f) => ASK_LOOSE_LABELS.includes(f[2])) || [])[2] || null;
    // "Tonight at 8" and "lunch at 12" are checked, against today's hours.
    if (!out.openNow && out.openAt == null) out.unchecked = [...ASK_UNCHECKED, 'dinner'].filter((w) => (w === meal || w !== 'dinner') && new RegExp(`\\b${w}\\b`).test(s));
    out.ignored.push(...s.split(/[\s,;.!?]+/).filter((w) => w && !ASK_STOP.has(w)));
    for (const v of Object.values(out.filters)) out.understood.push(...v);
    return out;
  }

  /* Michelin's stars and Bibs are given anew each year, so only the newest guide on file counts for a
     pick. A James Beard honor or a New York Times list stays what it was. */
  const awardYear = (a) => Number((/\d{4}$/.exec(a) || [0])[0]);
  const yearly = (a) => /^(?:Michelin|Bib)/.test(a);
  const newestGuide = (rows) => rows.reduce((y, r) => r.awards.reduce((z, a) => (yearly(a) ? Math.max(z, awardYear(a)) : z), y), 0);
  function askedAward(r, kinds, guide) {
    return r.awards.filter((a) => kinds.includes(awardKind(a)) && (!yearly(a) || awardYear(a) === guide))
      .sort((a, b) => awardYear(b) - awardYear(a))[0];
  }

  const OFFER = { Delivery: 'delivery', Takeout: 'takeout', 'Takes reservations': 'reservable' };
  /* Does the guide say this place has one of `values`? Unknown is not yes. */
  function has(r, { key, values }, guide) {
    if (key === 'award') return !!askedAward(r, values, guide);
    if (key === 'offers') return values.some((v) => r[OFFER[v]] === true);
    return values.some((v) => (v === 'Restaurant Week' ? r.restaurant_week === true : r.categories.includes(v)));
  }

  /* ---------- One answer: up to three picks for an Ask question ----------
     `found` are the rows that passed the question's filters, best score first; `guide` is the newest
     Michelin year. No picks when a part of the question was not understood, is more than the data can
     tell, or the address was not found: they would answer another question. The owner's score decides
     the order; nothing here adds to it. A name appears once, whichever branch scores best. */
  function answer(asked, found, { lost, guide, floor } = {}) {
    const none = (why, list = 'leaves that out') => ({ title: 'No picks for that', picks: [], note: `${why} The list below ${list}.` });
    if (asked.ignored.length) return none(`The page didn't understand “${asked.ignored.join(' ')}”.`);
    if (lost) return none(`“${lost}” could not be looked up.`);
    if (asked.mixed) return none('Each place is listed under one kind of food, so a mix can’t be checked.', 'shows either');
    if (asked.loose) return none(`The guide’s labels can’t tell which places fit “${asked.loose}”.`,
      ASK_LOOSE_LABELS.includes(asked.loose) ? 'has only those labelled that way' : 'is wider');
    if (asked.either) return none(asked.either[1] ? `The page can’t look for “${asked.either[0]}” or “${asked.either[1]}”, only for both.`
      : `The page can’t look for “${asked.either[0]}” or something else, only for both.`, 'shows only places that are both');
    const kinds = asked.filters.award;
    const hits = found.filter((r) => (asked.wantRating == null || r.rating >= asked.wantRating)
      && asked.all.every((x) => has(r, x, guide)));
    // Two offers, awards or kinds of meal: the list takes either, the picks have both.
    const wider = asked.all.some((x, i) => asked.all.some((y, j) => j < i && y.key === x.key)) ? ' The list below shows either.' : '';
    // With so few, what is missing matters: a sushi place is not under Japanese.
    const one = asked.filters.cuisine ? ' Each place is listed under one kind of food.' : '';
    const rated = `rated ${asked.wantRating || floor}+`;
    if (!hits.length) return { title: 'No picks for that', picks: [], note: `Nothing ${rated} fits all of it.${one}${wider}` };
    const picks = [];
    const names = new Set();
    for (const r of hits) {
      const name = fold(r.name);
      if (!names.has(name)) { names.add(name); picks.push(r); }
      if (picks.length === 3) break;
    }
    const unchecked = asked.unchecked.length ? ` Not checked: ${asked.unchecked.join(', ')}.` : '';
    return { picks, title: picks.length === 1 ? 'One pick' : `${picks.length === 2 ? 'Two' : 'Three'} picks`,
             note: (hits.length === 1 ? `The only place ${rated} that fits.${one}`
               : `The best of the ${hits.length.toLocaleString('en-US')} ${rated} that fit, counting how many people rated them.${picks.length < 3 ? one : ''}`)
               + (kinds && kinds.some(yearly) ? ` Only the ${guide} Michelin guide counts.` : '') + wider + unchecked };
  }

  /* Why this one: the facts on file that the question asked about, then its rating and newest award. */
  function pickReason(r, asked, { where, miles, time, guide } = {}) {
    const wants = asked.filters;
    const said = (key, v) => (wants[key] || []).includes(v);
    const why = [[r.cuisine, priceLabel(r.price)].filter(Boolean).join(', '), where];
    if (miles != null) why.push(`${miles < 0.1 ? 'under 0.1' : miles.toFixed(1)} mi away`);
    for (const c of r.categories) if (said('category', c)) why.push(c);
    if (said('category', 'Restaurant Week') && r.restaurant_week === true) why.push('Restaurant Week');
    // Only what the guide says of this place: "delivery or takeout" may be one of the two.
    if (said('offers', 'Delivery') && r.delivery === true) why.push('delivers');
    if (said('offers', 'Takeout') && r.takeout === true) why.push('takeout');
    if (said('offers', 'Takes reservations') && r.reservable === true) why.push('takes reservations');
    if (time) why.push(time);
    why.push(`${r.rating.toFixed(1)}★ from ${(r.reviews || 0).toLocaleString('en-US')} reviews`);
    const awards = asked.all.filter((x) => x.key === 'award').map((x) => askedAward(r, x.values, guide)).filter(Boolean);
    if (!awards.length) awards.push([...r.awards].sort((a, b) => awardYear(b) - awardYear(a))[0]);
    why.push(...new Set(awards));
    return why.filter(Boolean).join(' · ');
  }

  /* "Hours checked Nov 10, 2026": Google's hours are as old as the last look, so every pick says so. */
  function hoursChecked(r) {
    if (!r.hours || !r.hours.length) return 'No hours on file';
    const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(r.checked || '');
    if (!m) return 'Hours on file, check date unknown';
    return `Hours checked ${'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[m[2] - 1]} ${Number(m[3])}, ${m[1]}`;
  }

  /* Which restaurants the list draws from (owner ruling, issue #4 item 4): the page opens on the
     award winners; "Everything" adds the places found by Google's searches. Any other value is a
     bug, so it throws rather than quietly showing everything. */
  function inScope(r, scope) {
    if (scope === 'all') return true;
    if (scope === 'awards') return Array.isArray(r.awards) && r.awards.length > 0;
    throw new Error(`unknown scope ${scope}`);
  }

  /* The map's subway layer for a choice: 'all', '123456' (the 1/2/3 and 4/5/6) or 'off'. Each station
     keeps only the chosen routes, by display name, so the three S shuttles share one label. A missing
     subway file (null) gives an empty layer: the map still works. Same rule as nyc-deals' app.js. */
  const SUBWAY_CHOICES = { all: null, '123456': ['1', '2', '3', '4', '5', '6'], off: [] };
  function subwayLayer(subway, choice) {
    const only = SUBWAY_CHOICES[choice];
    if (!subway || (only && only.length === 0)) return { lines: [], stations: [] };
    const keep = (r) => !only || only.includes(r);
    const name = (r) => (subway.routes[r] ? subway.routes[r].name : r);
    const lines = subway.lines.filter((l) => keep(l.route))
      .map((l) => Object.assign({}, l, { color: (subway.routes[l.route] || {}).color || '#808183' }));
    const stations = [];
    for (const s of subway.stations) {
      const routes = s.routes.filter(keep);
      if (routes.length) stations.push(Object.assign({}, s, { label: [...new Set(routes.map(name))].join(' ') }));
    }
    return { lines, stations };
  }

  /* Where both maps (the free one and Google's) look: an address asked about, up close; one restaurant,
     closer; a linked restaurant's points, boxed; otherwise the four boroughs. pts are [lat, lng]. */
  const NYC_BOUNDS = [[40.57, -74.03], [40.92, -73.73]];
  function mapFit(pts, near, place) {
    if (near) return { center: [near.lat, near.lng], zoom: 15 };
    if (pts.length === 1) return { center: pts[0], zoom: 16 };
    if (place && pts.length) {
      const lats = pts.map((p) => p[0]), lngs = pts.map((p) => p[1]);
      return { bounds: [[Math.min(...lats), Math.min(...lngs)], [Math.max(...lats), Math.max(...lngs)]] };
    }
    return { bounds: NYC_BOUNDS };
  }

  /* ---------- the page's data file (data/page.json, written by nyceats/pagefile.py) ---------- */

  const DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

  /* "012:690+240 012:990+330" (days, opening minute + minutes open) -> [[day, h, m, day, h, m], ...] */
  function unpackHours(code) {
    if (typeof code !== 'string') return code;   // unknown, or a week the short form cannot say
    const out = [];
    for (const group of code.split(' ')) {
      const [days, span] = group.split(':');
      const [start, length] = span.split('+');
      const from = Number(start), to = from + Number(length);
      for (const d of days) {
        out.push([Number(d), Math.floor(from / 60), from % 60].concat(length === '' ? [null, null, null]
          : [(Number(d) + Math.floor(to / 1440)) % 7, Math.floor((to % 1440) / 60), to % 60]));
      }
    }
    return out.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2]);
  }

  /* The week in Google's words. The file carries the few weeks this gets wrong. */
  function hoursText(hours) {
    if (!hours || !hours.length) return null;
    if (hours.length === 1 && hours[0][3] == null) return DAY_NAMES.map((d) => `${d}: Open 24 hours`);
    const clock = (h, m) => `${h % 12 || 12}:${String(m).padStart(2, '0')}`;
    const half = (h) => (h >= 12 ? 'PM' : 'AM');
    return DAY_NAMES.map((name, i) => {
      const spans = hours.filter((p) => p[0] === (i + 1) % 7).map(([d1, h1, m1, d2, h2, m2]) => (
        `${clock(h1, m1)}${d1 === d2 && half(h1) === half(h2) ? '' : `\u202f${half(h1)}`}\u2009–\u2009${clock(h2, m2)}\u202f${half(h2)}`));
      return `${name}: ${spans.join(', ') || 'Closed'}`;
    });
  }

  /* Google's number for a place is the last 8 bytes of its place_id, lowest first. */
  function mapsLink(v, id, tails) {
    if (typeof v !== 'number') return v;
    if (v < 0) return `https://www.google.com/maps/place/?q=place_id:${id}`;
    const bytes = atob(id.replace(/-/g, '+').replace(/_/g, '/'));
    let cid = 0n;
    for (let i = bytes.length - 1; i >= bytes.length - 8; i -= 1) cid = cid * 256n + BigInt(bytes.charCodeAt(i));
    return `https://maps.google.com/?cid=${cid}${tails[v]}`;
  }

  /* The packed file -> { meta, restaurants }, the same rows as data/restaurants.json. */
  function unpack(file) {
    for (const k of Object.keys(file.columns)) {
      if (file.columns[k].length !== file.count) throw new Error(`the data file is damaged (${k})`);
    }
    const { maps_url: links, ...columns } = file.columns;
    const names = Object.keys(columns);
    const restaurants = Array.from({ length: file.count }, (_, i) => {
      // Worked out only when a card asks: 9,000 of each would hold up the first list on a phone.
      const r = {
        get hours_text() { return i in file.hours_text ? file.hours_text[i] : hoursText(this.hours); },
        get maps_url() { return mapsLink(links[i], this.id, file.maps_tails); },
      };
      for (const k of names) r[k] = columns[k][i];
      r.hours = unpackHours(r.hours);
      if (r.address && r.address.endsWith('*')) r.address = `${r.address.slice(0, -1)}, NY ${r.zip}, USA`;
      return r;
    });
    return { meta: file.meta, restaurants };
  }

  /* Which map to show: the free one (OpenStreetMap tiles), Google's, or both side by side. */
  const MAP_ENGINES = ['free', 'google', 'both'];

  root.EATS = { fold, isHttpURL, isOpenAt, nycNow, weightedRating, distanceMi, priceLabel, deliveryLinks,
                awardKind, parseAsk, clock, answer, pickReason, hoursChecked, newestGuide, inScope, subwayLayer, SUBWAY_CHOICES, mapFit, MAP_ENGINES, NYC_BOUNDS, unpack };
})(typeof window !== 'undefined' ? window : globalThis);
