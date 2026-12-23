#!/usr/bin/env python3
"""Synthetic tracked-object/patch/tree identity checks. No network or real repo writes."""
import importlib.util,json,os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
p=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("materialize",p/"materialize.py")
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

def git(root,*args):
 r=subprocess.run(["git","-c","core.hooksPath=/dev/null","-c","core.autocrlf=false",*args],cwd=root,env=m.git_env(),capture_output=True,check=True)
 return r.stdout
def put(root,n,text,mode=0o644):
 p=root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text);p.chmod(mode)
def init(root):
 root.mkdir();git(root,"init","-q");git(root,"config","user.name","Synthetic Test");git(root,"config","user.email","test@invalid.example")
def tree(root):
 git(root,"add","-A");return git(root,"write-tree").decode().strip()
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
  self.base=self.root/"original";self.pub=self.root/"public";self.pub.mkdir();init(self.base)
  files={"README.md":"original\n",".github/workflows/main.yml":"old workflow\n","nixos/default.nix":"old default\n","nixos/shioos/module.nix":"old module\n","tools/run":"#!/bin/sh\nexit 0\n"}
  for n,t in files.items():put(self.base,n,t,0o755 if n=="tools/run" else 0o644)
  bt=tree(self.base);git(self.base,"commit","-qm","fixture");self.commit=git(self.base,"rev-parse","HEAD").decode().strip()
  self.expected={}
  for ed in ("m19","current"):
   exp=self.root/("expect-"+ed);init(exp)
   for n,t in files.items():put(exp,n,t,0o755 if n=="tools/run" else 0o644)
   git(exp,"add","-A");git(exp,"commit","-qm","base")
   put(exp,"nixos/default.nix",ed+" default\n")
   put(exp,".github/workflows/main.yml",ed+" workflow\n")
   if ed=="m19":put(exp,"nixos/shioos/module.nix","m19 module\n")
   patch_bytes=git(exp,"diff","--unified=0","--",".github/workflows/main.yml","nixos/default.nix","nixos/shioos/module.nix")
   put(self.pub,"reproduction/"+ed+"-glue.patch",patch_bytes.decode())
   put(exp,"nixos/shioos/new.txt","same overlay\n");put(exp,"nixos/shioos/runner","#!/bin/sh\nexit 0\n",0o755)
   overlay=["nixos/shioos/new.txt","nixos/shioos/runner"]
   if ed=="current":
    put(exp,"nixos/shioos/module.nix","current module\n");overlay.append("nixos/shioos/module.nix")
   self.expected[ed]={"tree":tree(exp),"overlay":overlay,"patch":"reproduction/"+ed+"-glue.patch"}
  put(self.pub,"nixos/shioos/new.txt","same overlay\n");put(self.pub,"nixos/shioos/runner","#!/bin/sh\nexit 0\n",0o755);put(self.pub,"nixos/shioos/module.nix","current module\n")
  put(self.pub,"HISTORICAL SOURCES/irrelevant.txt","not in overlay\n")
  self.man={"base_commit":self.commit,"base_tree":bt,"editions":self.expected}
  self.write_manifest()
  # The source checkout's working-tree contents must never enter export.
  put(self.base,"README.md","dirty noncommitted bytes\n");put(self.base,"private-untracked.txt","ignore this\n")
  self.pin=patch.object(m,"BASE_COMMIT",self.commit);self.pin.start()
 def tearDown(self):
  self.pin.stop();self.tmp.cleanup()
 def write_manifest(self):put(self.pub,"source-manifest.json",json.dumps(self.man))
 def materialize(self,ed,out):return m.materialize(self.base,out,ed,self.pub)
 def test_both_editions_exact_git_tree(self):
  for ed in ("m19","current"):
   target=self.root/("out-"+ed);r=self.materialize(ed,target)
   self.assertEqual(r["verified_tree"],self.expected[ed]["tree"])
   self.assertEqual(m.tree_id(target),self.expected[ed]["tree"])
   self.assertEqual((target/"README.md").read_text(),"original\n")
   self.assertFalse((target/".git").exists());self.assertFalse((target/"private-untracked.txt").exists())
   self.assertFalse((target/"HISTORICAL SOURCES").exists())
   self.assertEqual((target/"tools/run").stat().st_mode&0o777,0o755)
   self.assertEqual((target/"nixos/shioos/runner").stat().st_mode&0o777,0o755)
  self.assertEqual((self.base/"README.md").read_text(),"dirty noncommitted bytes\n")
 def test_refuse_existing_and_inside_git(self):
  target=self.root/"existing";target.mkdir();put(target,"sentinel","preserve\n")
  for out in (target,self.base/"generated",self.pub/"generated",self.root/"expect-current"/"generated"):
   with self.assertRaises(m.ReproductionError):self.materialize("current",out)
  self.assertEqual((target/"sentinel").read_text(),"preserve\n")
 def test_wrong_verified_tree_keeps_destination_absent(self):
  self.man["editions"]["current"]["tree"]="0"*40;self.write_manifest()
  out=self.root/"failed"
  with self.assertRaises(m.ReproductionError):self.materialize("current",out)
  self.assertFalse(out.exists());self.assertFalse(list(self.root.glob(".shioos-materialize-*")))
 def test_overlay_symlink_and_not_allowed_glue(self):
  q=self.pub/"nixos/shioos/new.txt";q.unlink();q.symlink_to(self.base/"README.md")
  with self.assertRaises((m.ReproductionError,OSError)):self.materialize("m19",self.root/"failed1")
  q.unlink();put(self.pub,"nixos/shioos/new.txt","same overlay\n")
  put(self.pub,"reproduction/m19-glue.patch","diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-original\n+wrong\n")
  with self.assertRaises(m.ReproductionError):self.materialize("m19",self.root/"failed2")
 def test_wrong_base_commit_and_duplicate_overlay(self):
  self.man["base_commit"]="1"*40;self.write_manifest()
  with self.assertRaises(m.ReproductionError):self.materialize("m19",self.root/"bad")
  self.man["base_commit"]=self.commit;self.man["editions"]["m19"]["overlay"].append("nixos/shioos/new.txt");self.write_manifest()
  with self.assertRaises(m.ReproductionError):self.materialize("m19",self.root/"bad2")
if __name__=="__main__":unittest.main(verbosity=2)
