# Frontend / backend connection

## API health endpoint

The current API exposes:

- `GET /health`

A successful response is JSON:

```json
{
  "status": "ok",
  "service": "Klakstun Mail API"
}
```

## CORS

Set `CORS_ORIGINS` on the backend to a comma-separated list of exact frontend
origins. Include the scheme and host, and include a port when one is used.

Local development defaults are:

- `http://localhost:5500`
- `http://127.0.0.1:5500`

When deploying, add the exact origin used by the frontend. Do not use `*` as a
shortcut, and do not put API secrets in frontend configuration.

## Frontend helper

Load `frontend/backend-connection.js` after `frontend/config.js`:

```html
<script src="./config.js"></script>
<script src="./backend-connection.js"></script>
```

Then call the helper from the page's own UI code:

```javascript
window.KlakstunMailAPI.checkHealth()
  .then((result) => {
    console.log("API connected:", result.service);
  })
  .catch((error) => {
    console.error(error.message);
  });
```

The helper only checks connectivity. It does not create accounts, authenticate
users, or transmit passwords.
