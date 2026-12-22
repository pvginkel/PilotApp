// The fake editor's page: it holds a WebSocket under the editor's base path, as VS Code's holds
// its two, opens it again a second after it drops, and lists what the editor sends back.
const version = new URL('..', document.currentScript.src).href.replace(/\/$/, '');
const find = (name) => document.querySelector(`[data-testid="fake-editor.${name}"]`);
let socket;

function connect(reconnection) {
  const address = new URL(`${version}?reconnectionToken=fake-${Date.now()}&reconnection=${reconnection}`);
  address.protocol = address.protocol.replace('http', 'ws');
  socket = new WebSocket(address);
  find('socket').textContent = 'connecting';
  socket.addEventListener('open', () => {
    find('socket').textContent = 'open';
  });
  socket.addEventListener('message', (e) => {
    const echo = document.createElement('li');
    echo.textContent = e.data;
    find('echoes').append(echo);
  });
  socket.addEventListener('close', () => {
    find('socket').textContent = 'closed';
    setTimeout(connect, 1000, true);
  });
}

find('form').addEventListener('submit', (e) => {
  e.preventDefault();
  socket.send(find('message').value);
  find('message').value = '';
});
connect(false);
