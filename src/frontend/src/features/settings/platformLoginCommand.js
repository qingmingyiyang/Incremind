export function xiaohongshuLoginCommand(value) {
  let url;
  try { url = new URL(value); }
  catch { return null; }
  const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback))
    || url.username || url.password || url.port === '0'
    || !/^(?:[A-Za-z0-9.-]+|\[[A-Fa-f0-9:]+\])$/.test(url.hostname)) return null;
  return `.\\.venv\\Scripts\\python.exe tools\\xiaohongshu_login.py --server ${url.origin}`;
}
