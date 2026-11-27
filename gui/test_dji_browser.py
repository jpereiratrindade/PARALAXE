"""Firefox integration for DJI folder review and explicit confirmation.
Run with python -m gui.test_dji_browser (Firefox, ffmpeg, and local ODM Podman image).
"""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from gui.server import Handler, Workspace


def run():
    with tempfile.TemporaryDirectory(prefix='paralaxe-dji-browser-') as directory:
        root = Path(directory); source = root / 'originals'; source.mkdir()
        datasets = root / 'projects'; (datasets / 'flight' / 'images').mkdir(parents=True)
        (datasets / 'flight' / 'images' / 'sample.jpg').touch()
        video = source / 'clip.MP4'
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=320x240:rate=10', '-t', '6', '-c:v', 'mpeg4', str(video)], check=True)
        shutil.copyfile(video, source / 'composed.MP4')
        def stamp(ms): return f'00:00:{ms // 1000:02d},{ms % 1000:03d}'
        video.with_suffix('.SRT').write_text('\n\n'.join(f'''{i+1}
{stamp(i*100)} --> {stamp((i+1)*100)}
FrameCnt: {i+1}, DiffTime: 100ms
2026-11-26 15:49:{30+i//10:02d}.{i%10*100:03d}
[latitude: -20.123456] [longitude: -40.654321] [rel_alt: 60.000 abs_alt: 239.444]''' for i in range(60)))
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.workspace = Workspace(datasets, engine='podman')
        server.token = 'dji-test-token'; server.authority = f'127.0.0.1:{server.server_port}'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0)); port = probe.getsockname()[1]
        profile = root / 'profile'; profile.mkdir()
        (profile / 'user.js').write_text(f'user_pref("marionette.port", {port});\n')
        browser = subprocess.Popen(['firefox', '--headless', '--no-remote', '--profile', str(profile), '--marionette'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        client = None
        try:
            for _ in range(100):
                try: client = socket.create_connection(('127.0.0.1', port), timeout=1); break
                except OSError: time.sleep(.1)
            if client is None: raise RuntimeError('Firefox automation unavailable')
            client.settimeout(60)
            def receive():
                prefix = b''
                while not prefix.endswith(b':'): prefix += client.recv(1)
                size = int(prefix[:-1]); body = b''
                while len(body) < size: body += client.recv(size-len(body))
                return json.loads(body)
            receive(); sequence = 0
            def call(command, params=None):
                nonlocal sequence
                sequence += 1; body = json.dumps([0, sequence, command, params or {}]).encode()
                client.sendall(str(len(body)).encode()+b':'+body); result = receive()
                if result[2]: raise RuntimeError(result[2]['message'])
                return result[3]
            def script(code):
                result = call('WebDriver:ExecuteAsyncScript', {'script':'const done=arguments[arguments.length-1];(async()=>{const $=id=>document.getElementById(id);'+code+'})().then(done).catch(e=>done({error:e.message}));', 'args':[]})['value']
                if isinstance(result, dict) and result.get('error'): raise RuntimeError(result['error'])
                return result
            call('WebDriver:NewSession', {'capabilities':{}})
            call('WebDriver:SetTimeouts', {'script':60000})
            call('WebDriver:Navigate', {'url':f'http://{server.authority}/#analise'})
            result = script('''await loadProjects();$('dji-path').value='''+json.dumps(str(source))+''';
                $('dji-inspect').click();
                for(let i=0;i<500&&$('dji-inspect').disabled;i++)await new Promise(r=>setTimeout(r,50));
                return {status:$('dji-status').textContent,items:$('dji-files').children.length,disabled:$('dji-start').disabled};''')
            assert 'Pares verificados' in result['status'] and result['items']==2 and result['disabled'], result
            result = script("""$('dji-confirm').click();$('dji-destination').value='new-project';$('dji-destination').dispatchEvent(new Event('input'));
                return {enabled:!$('dji-start').disabled,review:!$('dji-review').hidden};""")
            assert result == {'enabled':True,'review':True}, result
            result = script("""$('dji-interval').value='3';$('dji-interval').dispatchEvent(new Event('input'));
                return {hidden:$('dji-review').hidden,disabled:$('dji-start').disabled,review:!$('dji-review').hidden};""")
            assert result == {'hidden':True,'disabled':True,'review':False}, result
            result = script('''$('split-enabled').click();$('split-size').value='150';$('split-overlap').value='30';
                const config=configuration();const preview=await api('preview',config);
                return {enabled:!$('split-size').disabled,size:config.split,overlap:config['split-overlap'],command:preview.command};''')
            assert result['enabled'] and result['size']==150 and result['overlap']==30, result
            assert '--split' in result['command'] and '--split-overlap' in result['command'], result
            result = script("$('split-enabled').click();return {disabled:$('split-size').disabled,split:configuration().split};")
            assert result == {'disabled':True,'split':0}, result
            from gui.assistance import recommend
            def assisted_preflight(config):
                report = {'photos':1,'videos':[],'sample_count':0,'samples':[], 'warnings':[], 'errors':[],
                          'limitations':'Dados sintéticos para testar a interface.',
                          'georeferencing':{'ready':True,'valid':1,'checked':1,'examples':[],'method':'synthetic'}}
                report['assistance'] = recommend(report, config, {}, 64*2**30, compatible_previous=True)
                return report
            server.workspace.preflight = assisted_preflight
            result = script("""await checkInputs(true);
                $('confirm-georeferencing').checked=true;
                const button=[...$('preflight-report').querySelectorAll('button')].find(b=>b.textContent==='Preencher configurações sugeridas');
                if(!button)throw new Error('Recomendação ausente');button.click();
                for(let i=0;i<200;i++) {
                    await new Promise(r=>setTimeout(r,50));
                    if($('confirm-georeferencing')&&!$('confirm-georeferencing').checked)break;
                }
                return {compatible:$('compatible-texturing').checked, confirmed:$('confirm-georeferencing').checked,
                        applied:configuration()['assistance-applied']};""")
            assert result == {'compatible':True,'confirmed':False,'applied':['compatible_texturing']}, result
            assert server.workspace.state == 'idle' and server.workspace.process is None
            for width in (390,1440):
                call('WebDriver:SetWindowRect', {'width':width,'height':1000})
                result = script("""return {overflow:document.documentElement.scrollWidth>innerWidth+1,visible:!$('analise').hidden};""")
                assert result['visible'] and not result['overflow'], (width,result)
            assert [p.name for p in datasets.iterdir()] == ['flight']
            assert server.workspace.datasets == datasets
            print('Firefox: revisão MP4/SRT, confirmação, invalidação de parâmetros e layouts 390/1440 px passaram; split configurável verificado; nenhum levantamento criado automaticamente.')
        finally:
            if client: client.close()
            browser.terminate()
            try: browser.wait(timeout=10)
            except subprocess.TimeoutExpired: browser.kill(); browser.wait()
            server.shutdown(); server.server_close()


if __name__ == '__main__': run()
