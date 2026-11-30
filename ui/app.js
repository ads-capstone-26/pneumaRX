const $ = (selector) => document.querySelector(selector);
const labels = {
  completed: 'Review passed', executed_unvalidated: 'Executed · Not reviewed',
  needs_clarification: 'Clarification needed', unanswerable: 'Not answerable with this data',
  insufficient_evidence: 'Insufficient review evidence', validation_error: 'Review failed · Result withheld',
  validation_failure: 'Review unavailable · Result withheld', execution_failure: 'Execution failed',
  figure2_failure: 'Intent understanding failed', needs_information_adjustment: 'Information adjustment needed',
};
let config;
let busy = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

function details(parent, title, value) {
  if (value === undefined || value === null) return;
  const panel = element('details');
  panel.append(element('summary', title), element('pre', typeof value === 'string' ? value : JSON.stringify(value, null, 2)));
  parent.append(panel);
}

function cellValue(value) {
  return value === null || value === undefined ? 'NULL' : typeof value === 'object' ? JSON.stringify(value) : String(value);
}

function renderOutcome(outcome, question) {
  const card = element('article');
  const top = element('div', null, 'result-top');
  const style = outcome.status === 'completed' ? 'good' : /failure|error/.test(outcome.status) ? 'bad' : '';
  top.append(element('span', labels[outcome.status] || outcome.status, 'status ' + style));
  if (typeof outcome.elapsed_seconds === 'number') top.append(element('span', `${outcome.elapsed_seconds.toFixed(1)} s`, 'elapsed'));
  card.append(top, element('h2', question));
  const p = outcome.presentation || {};
  const f2 = outcome.figure2_result || {};
  const explanation = p.result_explanation || f2.reason || outcome.reason;
  if (explanation) card.append(element('p', explanation));
  if (p.explanation && p.explanation !== explanation) card.append(element('p', p.explanation));
  if (f2.clarification_questions?.length) {
    const list = element('ul', null, 'clarification');
    f2.clarification_questions.forEach((q) => list.append(element('li', q)));
    card.append(list, element('p', 'Add the requested details to your question above, then run it again.'));
  }
  // Respect the backend's presentation boundary, even when raw rows exist.
  const result = p.disposition === 'withheld' ? null : p.result;
  if (result) {
    const rows = result.rows || [];
    const columns = (result.schema || result.result_schema || []).map((c) => c.name);
    if (!columns.length && rows.length) columns.push(...Object.keys(rows[0]));
    if (rows.length === 1 && columns.length === 1) {
      card.append(element('div', cellValue(rows[0][columns[0]]), 'scalar'), element('div', columns[0], 'scalar-label'));
    } else {
      const wrap = element('div', null, 'table-wrap');
      const table = element('table');
      const head = element('thead');
      const tr = element('tr');
      columns.forEach((col) => { const th = element('th', col); th.scope = 'col'; tr.append(th); });
      head.append(tr);
      const body = element('tbody');
      rows.slice(0, 100).forEach((row) => {
        const rowElement = element('tr');
        columns.forEach((col) => rowElement.append(element('td', cellValue(row[col]))));
        body.append(rowElement);
      });
      table.append(head, body);
      wrap.append(table);
      card.append(wrap);
      if (!rows.length) card.append(element('p', 'Query completed. No matching records were found.'));
    }
    card.append(element('p', `${result.row_count ?? rows.length} row(s)${rows.length > 100 ? ' · Showing the first 100 rows. Download the complete result below.' : ''}`, 'row-count'));
    const download = element('button', 'Download result JSON', 'download');
    download.type = 'button';
    download.addEventListener('click', () => {
      const blob = new Blob([JSON.stringify({question, status: outcome.status, presentation: p}, null, 2)], {type: 'application/json'});
      const url = URL.createObjectURL(blob);
      const a = element('a');
      a.href = url; a.download = 'pneumarx-result.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    card.append(download);
  }
  details(card, 'View SQL', outcome.query_plan?.sql);
  details(card, 'View intent', outcome.intent_spec || outcome.figure2_result);
  details(card, 'Review details', outcome.review);
  if (p.limitations?.length) details(card, 'Review scope and limitations', p.limitations.join('\n'));
  $('#results').prepend(card);
}

$('#query-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const question = $('#question').value.trim();
  if (!question || busy || !config) return;
  busy = true;
  $('#submit').disabled = true;
  $('#example').disabled = true;
  $('#question').readOnly = true;
  $('#error').hidden = true;
  const start = Date.now();
  const update = () => { $('#progress').textContent = `Understanding, querying, and reviewing… ${Math.floor((Date.now() - start) / 1000)} s`; };
  update();
  const timer = setInterval(update, 1000);
  try {
    const response = await fetch('/api/query', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({question})});
    const outcome = await response.json();
    if (!response.ok) throw new Error(outcome.error?.message || `Request failed (${response.status})`);
    renderOutcome(outcome, question);
  } catch (error) {
    $('#error').textContent = error.message === 'Failed to fetch' ? 'Connection lost. Check that the local server is still running.' : error.message;
    $('#error').hidden = false;
  } finally {
    clearInterval(timer);
    $('#progress').textContent = '';
    $('#submit').disabled = false;
    $('#example').disabled = false;
    $('#question').readOnly = false;
    busy = false;
  }
});

$('#question').addEventListener('keydown', (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
    event.preventDefault(); $('#query-form').requestSubmit();
  }
});
$('#example').addEventListener('click', () => {
  if (!config) return;
  $('#question').value = config.example;
  $('#question').focus();
});

async function initialize() {
  try {
    const response = await fetch('/api/config');
    if (!response.ok) throw new Error('Unable to connect to the server');
    config = await response.json();
    $('#connection').textContent = config.mode === 'demo' ? 'Offline demo · Synthetic data' : 'Local server connected';
    $('#connection').classList.add('ready');
    [config.mode === 'demo' ? 'Offline demo' : 'Live query', config.dataset, config.model].forEach((tag) => $('#context').append(element('span', tag, 'tag')));
    $('#submit').disabled = false;
    $('#example').disabled = false;
    if (config.mode === 'demo') $('#question').value = config.example;
  } catch (error) {
    $('#connection').textContent = 'Connection failed';
    $('#error').textContent = 'Cannot reach the local server. Restart ui/start.sh, then refresh this page.';
    $('#error').hidden = false;
  }
}
initialize();
