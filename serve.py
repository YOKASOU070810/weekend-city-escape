"""Serve the local study build on loopback only, using a stable origin for favorites."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote,urlsplit
import webbrowser

here=Path(__file__).resolve().parent
build=here/'dist' if (here/'dist/index.html').is_file() else here
library=build.parent/'本地图库'
class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        parts=unquote(urlsplit(path).path).strip('/').split('/')
        if len(parts)==2 and parts[0]=='本地图库':
            candidate=(library/parts[1]).resolve()
            if candidate.parent==library and candidate.suffix in {'.jpg','.webp','.png','.json'}:
                return str(candidate)
        return super().translate_path(path)

    def list_directory(self,path):
        self.send_error(404)
    def end_headers(self):
        self.send_header('Cache-Control','no-cache' if self.path.endswith('.json') else 'private, max-age=0')
        super().end_headers()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8126)
    parser.add_argument('--no-open',action='store_true')
    args=parser.parse_args()
    if not (build/'atlas/country.json').is_file():raise SystemExit('First run npm install and npm run build.')
    handler=partial(Handler,directory=str(build))
    for port in range(args.port,args.port+12):
        try:
            server=ThreadingHTTPServer(('127.0.0.1',port),handler)
            break
        except OSError:
            if port==args.port+11:raise
    with server:
        url='http://127.0.0.1:'+str(server.server_port)+'/'
        print(url,flush=True)
        if not args.no_open:webbrowser.open(url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
