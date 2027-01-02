import ast, tempfile, unittest, uuid, shutil
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
SOURCE=Path(__file__).resolve().parents[1]/'source/local_start_routes.py'
class TestCleanup(unittest.TestCase):
    def test_failed_four_then_retry(self):
        for failure in (ValueError, OSError):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp); storage=root/'jobs'; storage.mkdir()
                paths=[root/f'Q{i}.mp4' for i in range(1,5)]
                for p in paths: p.write_bytes(b'fixture')
                pending=[]; rows=[]; bad={paths[2]}; launch=Mock(return_value=NS(id=42))
                def place(src,d):
                    d.mkdir(); return src
                def probe(src,d):
                    if src in bad: raise failure('synthetic')
                    return {'duration_s':1800.0}
                def commit(): rows.extend(pending); pending.clear()
                db=NS(add=pending.append,commit=commit,rollback=pending.clear)
                ns=dict(Path=Path,uuid=uuid,shutil=shutil,Tracking3DJob=lambda **kw:NS(**kw),_dir=lambda j:storage/j.token,_probe=probe,_place_video=place,Request=object,Session=object,Form=lambda x:x,Depends=lambda x:x,get_db=None,local_user=lambda *a:NS(id=1),VIDEO_EXT={'.mp4'},RedirectResponse=lambda url,status_code:NS(url=url,status_code=status_code),launch_match=launch)
                tree=ast.parse(SOURCE.read_text(encoding='utf-8'))
                nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_import_one','start_local')]
                for n in nodes:n.decorator_list=[]
                exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),'exec'),ns)
                run=lambda:ns['start_local'](None,list(map(str,paths)),'','Équipe A','Équipe B',db)
                self.assertIn('erreur=',run().url); self.assertEqual(list(storage.iterdir()),[]); self.assertEqual(rows,[]); launch.assert_not_called()
                bad.clear(); self.assertEqual(run().url,'/analyser/match/42'); self.assertEqual(len(rows),4); self.assertEqual(len(list(storage.iterdir())),4); self.assertTrue(all(p.read_bytes()==b'fixture' for p in paths))
if __name__=='__main__':unittest.main()
