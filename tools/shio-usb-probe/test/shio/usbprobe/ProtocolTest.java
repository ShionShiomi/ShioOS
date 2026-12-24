package shio.usbprobe;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;

public class ProtocolTest {
    static class Fake implements Protocol.Transport {
        ArrayDeque<String> replies=new ArrayDeque<>();
        ArrayList<String> cmds=new ArrayList<>();
        int bytes, failAt=-1, maxWrite=Integer.MAX_VALUE;
        boolean commandFail, badData;
        Fake(String... r) { replies.addAll(Arrays.asList(r)); }
        public int write(byte[] b,int off,int len) {
            if(b[off]!=0) {
                cmds.add(new String(b,off,len,StandardCharsets.US_ASCII));
                return commandFail?len-1:len;
            }
            if(failAt>=0 && bytes>=failAt) return -1;
            int w=Math.min(maxWrite,len); bytes+=w; return w;
        }
        public int read(byte[] b) {
            if(replies.isEmpty()) return -1;
            byte[] r=replies.remove().getBytes(StandardCharsets.US_ASCII);
            System.arraycopy(r,0,b,0,r.length); return r.length;
        }
    }
    static int count=0;
    static void check(boolean v) { if(!v) throw new AssertionError(); }
    static Fake good(int size){return new Fake("OKAYcanoe","OKAYno","OKAY0x30000000",String.format("DATA%08x",size),"OKAY");}
    static void ok(int size,int chunk,int maxWrite) throws Exception {
        Fake f=good(size); f.maxWrite=maxWrite;
        new Protocol(f,x->{}).run(size,chunk);
        check(f.bytes==size);
        check(f.cmds.equals(Arrays.asList("getvar:product","getvar:is-userspace","getvar:max-download-size",String.format("download:%08x",size))));
        count++;
    }
    static void bad(Fake f,int expectedBytes) throws Exception {
        Protocol p=new Protocol(f,x->{});
        try {p.run(4096,512);throw new AssertionError("unexpected success");}catch(IOException expected){}
        check(f.bytes==expectedBytes);
        int prev=f.cmds.size();
        try {p.run(4096,512);throw new AssertionError("unexpected retry");}catch(IOException expected){}
        check(prev==f.cmds.size());count++;
    }
    public static void main(String[] args) throws Exception {
        for(int s:new int[]{4096,1048576,25710592}) for(int c:new int[]{512,4096,16384}) ok(s,c,Integer.MAX_VALUE);
        ok(4096,512,137);
        bad(new Fake("OKAYother"),0);
        bad(new Fake("OKAYcanoe","OKAYyes"),0);
        bad(new Fake("OKAYcanoe","OKAYno","OKAYbad"),0);
        bad(new Fake("OKAYcanoe","OKAYno","OKAY2000"),0);
        bad(new Fake("OKAYcanoe","OKAYno","OKAY999999999","DATA00001001"),0);
        bad(new Fake("OKAYcanoe","OKAYno","OKAY999999999","FAIL"),0);
        bad(new Fake("OKAYcanoe","OKAYno","OKAY999999999","DATA00001000","FAIL"),4096);
        Fake f=good(4096);f.failAt=1024;bad(f,1024);
        f=good(4096);f.commandFail=true;bad(f,0);
        bad(new Fake(),0);
        bad(new Fake("BAD"),0);
        f=new Fake("INFOx","OKAYcanoe","OKAYno","OKAY805306368","DATA00001000","INFOx","OKAY");
        new Protocol(f,x->{}).run(4096,512);check(f.bytes==4096);count++;
        System.out.println("PASS "+count+" protocol scenarios; command allowlist verified");
    }
}
