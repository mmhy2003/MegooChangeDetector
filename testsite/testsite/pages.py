"""HTML for each page of the test site."""

from html import escape

from testsite.store import Order

# How each storage kind reads and writes its token in the browser.
TOKEN_SCRIPTS = {
    "local": """
const readToken = async () => localStorage.getItem('token');
const writeToken = async (token) => localStorage.setItem('token', token);
""",
    "session": """
const readToken = async () => sessionStorage.getItem('token');
const writeToken = async (token) => sessionStorage.setItem('token', token);
""",
    # Swaps the token on every visit, clearing everything else the way some sites do.
    "session-renewing": """
const readToken = async () => {
  const headers = {Authorization: `Bearer ${sessionStorage.getItem('token')}`};
  const response = await fetch('/api/renew', {method: 'POST', headers});
  if (!response.ok) return null;
  const {token} = await response.json();
  await writeToken(token);
  return token;
};
const writeToken = async (token) => {
  sessionStorage.clear();
  sessionStorage.setItem('token', token);
};
""",
    "indexeddb": """
const done = (request) => new Promise((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
const openStore = async (mode) => {
  const request = indexedDB.open('auth', 1);
  request.onupgradeneeded = () => request.result.createObjectStore('kv');
  return (await done(request)).transaction('kv', mode).objectStore('kv');
};
const readToken = async () => done((await openStore('readonly')).get('token'));
const writeToken = async (token) => done((await openStore('readwrite')).put(token, 'token'));
""",
}


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{ font: 16px/1.5 sans-serif; margin: 24px; }}
label, input, select, button {{ display: block; width: 100%; box-sizing: border-box; font: inherit; }}
input, select, button {{ padding: 10px; margin: 4px 0 16px; }}
</style></head><body>{body}</body></html>"""


_CREDENTIAL_FIELDS = """
<label for="username">Username</label><input id="username" name="username" autocomplete="username">
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password">
<button>Log in</button>"""


def login(kind: str, wrong: bool = False) -> str:
    message = "<p>Wrong username or password</p>" if wrong else ""
    form = f'<form method="post" action="/{kind}/login">{_CREDENTIAL_FIELDS}</form>'
    return _page("Log in", f"<h1>Trade account</h1>{message}{form}")


def token_login(kind: str) -> str:
    return _page("Log in", f"""<h1>Trade account</h1><p id="message"></p>
<form>{_CREDENTIAL_FIELDS}</form>
<script>{TOKEN_SCRIPTS[kind]}
document.querySelector('form').addEventListener('submit', async (event) => {{
  event.preventDefault();
  const response = await fetch('/api/{kind}/login', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify(Object.fromEntries(new FormData(event.target))),
  }});
  if (!response.ok) {{
    document.getElementById('message').textContent = 'Wrong username or password';
    return;
  }}
  await writeToken((await response.json()).token);
  location.href = '/{kind}/orders';
}});
</script>""")


def tricky_login() -> str:
    return _page("Log in", """<h1>Trade account</h1><p id="message"></p>
<label for="region">Region</label>
<select id="region" name="region">
  <option value="">Choose a region</option>
  <option value="eu">Europe</option>
  <option value="us">United States</option>
</select>
<button id="continue">Continue</button>
<script>
document.getElementById('continue').addEventListener('click', () => {
  if (document.getElementById('region').value !== 'eu') {
    document.getElementById('message').textContent = 'Your account is in Europe';
    return;
  }
  window.open('/tricky/popup', 'login', 'width=400,height=500');
});
</script>""")


def tricky_signed_in() -> str:
    return _page("Signed in", """<p>Signed in</p>
<script>window.opener.location.href = '/tricky/orders'; window.close();</script>""")


def orders(order: Order) -> str:
    return _page("Your orders", f"""<h1>Your orders</h1>
<p>Delivery date: <span id="delivery-date">{escape(order.delivery_date)}</span></p>
<p>Order status: <span id="order-status">{escape(order.status)}</span></p>""")


def token_orders(kind: str) -> str:
    """Nothing about orders is in the page until the token has been accepted."""
    return _page("Trade account", f"""<main></main>
<template><h1>Your orders</h1>
<p>Delivery date: <span id="delivery-date"></span></p>
<p>Order status: <span id="order-status"></span></p></template>
<script>{TOKEN_SCRIPTS[kind]}
(async () => {{
  const token = await readToken();
  const response = token && await fetch('/api/orders', {{headers: {{Authorization: `Bearer ${{token}}`}}}});
  if (!response || !response.ok) {{
    location.replace('/{kind}/login');
    return;
  }}
  const order = await response.json();
  const content = document.querySelector('template').content.cloneNode(true);
  content.querySelector('#delivery-date').textContent = order.delivery_date;
  content.querySelector('#order-status').textContent = order.status;
  document.querySelector('main').append(content);
}})();
</script>""")


def challenge() -> str:
    """Passes itself after a second, unless the browser says it is automated."""
    return _page("Just a moment...", """<p>Checking your browser</p>
<script>
setTimeout(async () => {
  if (navigator.webdriver) return;
  await fetch('/challenge/solve', {method: 'POST'});
  location.reload();
}, 1000);
</script>""")


def wall() -> str:
    """Lets anyone in whose browser runs scripts."""
    return _page("One moment", """<p>One moment</p>
<script>document.cookie = 'passed=1'; setTimeout(() => location.reload(), 300);</script>""")
