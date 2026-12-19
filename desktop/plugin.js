// Decision Ledger — Desktop Decision Board (read-only).
//
// Approval receipts pane over the plugin's GET-only backend
// (dashboard/plugin_api.py, mounted at /api/plugins/decision-ledger/).
// There is deliberately no approve action here: confirmation requires the
// foreground operator console (`hermes decision-ledger`), so this pane only
// displays the command for pending proposals.
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const STATUS_WORDS = {
  proposed: 'Awaiting your review',
  approved: 'Confirmed scope',
  conditional: 'Conditions remain',
  rejected: 'Not accepted',
  revoked: 'Withdrawn',
  superseded: 'Replaced',
}

function clean(value) {
  return String(value == null ? '' : value).replace(
    /[\p{Cf}\u0000-\u0008\u000b-\u001f\u007f-\u009f]/gu,
    (c) => '\\u' + c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0'),
  )
}

function chainNote(chain) {
  if (!chain) return null
  if (chain.state === 'broken') {
    return 'WARNING: event hash chain verification FAILED at event ' +
      chain.first_bad_seq + '. Receipt history may have been altered ' +
      'outside the plugin. Inspect before relying on it.'
  }
  if (chain.state === 'ok') {
    return 'Event hash chain verified (' + chain.chained + ' chained events).'
  }
  if (chain.state === 'pre_chain' || chain.state === 'not_started') {
    return 'Pre-0.4.0 history is not hash-chained yet.'
  }
  return null
}

function Receipt({ receipt }) {
  const r = receipt
  const children = [
    jsx('div', { children: clean(r.project) + ' / ' + clean(r.topic) }, 'head'),
    jsx('div', { children: (STATUS_WORDS[r.status] || r.status) +
      ' · ' + String(r.status).toUpperCase() }, 'status'),
    jsx('p', { children: clean(r.scope) }, 'scope'),
  ]
  if (r.conditions && r.conditions.length) {
    children.push(jsxs('div', {
      children: [jsx('strong', { children: 'Conditions' }, 'h')].concat(
        r.conditions.map((c, i) => jsx('p', { children: clean(c) }, 'c' + i))),
    }, 'conditions'))
  }
  const trail = [{ action: 'proposed', created_at: r.created_at }].concat(r.events || [])
  children.push(jsxs('div', {
    children: [jsx('strong', { children: 'Decision trail' }, 'h')].concat(
      trail.map((e, i) => jsx('div', {
        children: clean(e.action) + ' · ' + clean(e.created_at),
      }, 'e' + i))),
  }, 'trail'))
  children.push(jsx('code', { children: clean(r.token) }, 'token'))
  if (r.status === 'proposed') {
    children.push(jsxs('div', {
      children: [
        jsx('p', { children: 'Your review. Your decision. In a foreground ' +
          'terminal on the Hermes host, run: hermes decision-ledger — then ' +
          'at its operator prompt enter:' }, 'p1'),
        jsx('code', { children: 'approve ' + clean(r.token) }, 'cmd'),
        jsx('p', { children: 'Inspect the full preview. Personally type ' +
          'confirm REVIEW_CODE in that same session only if you agree. ' +
          'This board is read-only and cannot approve.' }, 'p2'),
      ],
    }, 'review'))
  }
  return jsxs('section', { children }, r.id)
}

function Board({ ctx }) {
  const [state, setState] = useState({ loading: true, error: null, data: null })

  const load = () => {
    setState((s) => ({ ...s, loading: true }))
    ctx.rest('/receipts?offset=0')
      .then((data) => setState({ loading: false, error: null, data }))
      .catch(() => setState((s) => ({
        loading: false,
        error: 'Could not read the ledger. No records were changed. Try Refresh.',
        data: s.data,
      })))
  }

  useEffect(load, [])

  const children = [
    jsx('h2', { children: 'What exactly did I agree to?' }, 'title'),
    jsx('p', { children: 'Approval receipts, read-only. A proposal is a ' +
      'possibility; a confirmed receipt records the exact scope you reviewed.' }, 'intro'),
    jsx('button', { type: 'button', onClick: load, children: 'Refresh' }, 'refresh'),
  ]
  if (state.loading && !state.data) {
    children.push(jsx('p', { children: 'Reading your ledger…' }, 'loading'))
  }
  if (state.error) {
    children.push(jsx('p', { role: 'alert', children: state.error }, 'error'))
  }
  const data = state.data
  if (data) {
    const note = chainNote(data.chain)
    if (note) children.push(jsx('p', { role: 'status', children: note }, 'chain'))
    const rows = data.decisions || []
    if (!rows.length) {
      children.push(jsx('p', { children: 'No receipts yet. Ask Hermes to draft ' +
        'a Decision Ledger proposal; it stays proposed until you review and ' +
        'confirm in the operator console.' }, 'empty'))
    }
    rows.forEach((r) => children.push(jsx(Receipt, { receipt: r }, r.id)))
    if (data.next_offset != null) {
      children.push(jsx('p', { children: 'Showing ' + rows.length + ' of ' +
        data.total + ' records.' }, 'count'))
    }
  }
  children.push(jsx('p', { children: 'A decision record, not an execution ' +
    'firewall. Missing receipts mean unknown.' }, 'footer'))
  return jsxs('div', { children })
}

export default {
  id: 'decision-ledger',
  name: 'Decision Ledger',
  register(ctx) {
    ctx.register({
      id: 'board',
      area: 'panes',
      title: 'Decision Ledger',
      data: { placement: 'right', width: '380px' },
      render: () => jsx(Board, { ctx }),
    })
  },
}
