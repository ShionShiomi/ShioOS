package shio.usbprobe;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

final class Protocol {
    interface Transport {
        int write(byte[] b, int off, int len);
        int read(byte[] b);
    }
    interface Log { void line(String s); }
    private final Transport io;
    private final Log log;
    private boolean broken;
    Protocol(Transport io, Log log) { this.io=io; this.log=log; }

    private IOException fail(String reason) {
        broken=true;
        return new IOException(reason+"; stop and reconnect before retry");
    }
    private void command(String cmd) throws IOException {
        if (broken) throw new IOException("Transport already failed");
        byte[] b=cmd.getBytes(StandardCharsets.US_ASCII);
        int n=io.write(b,0,b.length);
        if(n!=b.length) throw fail("Command write "+n+"/"+b.length);
        log.line("TX "+cmd);
    }

    private String response(String expected) throws IOException {
        byte[] b=new byte[256];
        for(int i=0;i<32;i++) {
            int n=io.read(b);
            if(n<4 || n>b.length) throw fail("Response read "+n);
            String tag=new String(b,0,4,StandardCharsets.US_ASCII);
            String value=new String(b,4,n-4,StandardCharsets.US_ASCII);
            // Log only status, not arbitrary device identifiers or INFO contents.
            if(tag.equals("INFO") || tag.equals("TEXT")) { log.line("RX "+tag); continue; }
            if(tag.equals("FAIL")) throw fail("Device returned FAIL");
            if(!tag.equals(expected)) throw fail("Unexpected response tag "+tag.replaceAll("[^A-Z]","?"));
            log.line("RX "+tag);
            return value;
        }
        throw fail("Too many INFO responses");
    }

    private String variable(String name) throws IOException {
        command("getvar:"+name);
        return response("OKAY");
    }

    void run(int size, int chunk) throws IOException {
        if(size!=4096 && size!=1048576 && size!=25710592)
            throw new IllegalArgumentException("Unsupported test size");
        if(chunk!=512 && chunk!=4096 && chunk!=16384)
            throw new IllegalArgumentException("Unsupported chunk size");
        String product=variable("product");
        if(!product.trim().equals("canoe")) throw fail("Not the expected canoe device");
        if(!variable("is-userspace").trim().equals("no")) throw fail("Not bootloader fastboot");
        String max=variable("max-download-size").trim();
        long limit;
        try {
            limit=(max.startsWith("0x")||max.startsWith("0X"))?
                Long.parseLong(max.substring(2),16):Long.parseLong(max);
        } catch(NumberFormatException ex) { throw fail("Cannot parse max-download-size"); }
        if(limit<size) throw fail("Reported download limit too small");
        log.line("Confirmed canoe, bootloader fastboot, limit="+limit);
        command(String.format(Locale.ROOT,"download:%08x",size));
        String announced=response("DATA");
        if(!announced.matches("[0-9a-fA-F]{8}") || Long.parseLong(announced,16)!=size)
            throw fail("DATA length mismatch");
        byte[] payload=new byte[chunk]; // synthetic zero-filled bytes only
        int sent=0, nextReport=0, partial=0;
        long begin=System.nanoTime();
        while(sent<size) {
            int take=Math.min(chunk,size-sent);
            int n=io.write(payload,0,take);
            if(n<=0 || n>take) throw fail("DATA write failed at "+sent+"/"+size+" (returned "+n+", requested "+take+")");
            if(n<take) partial++;
            sent+=n;
            if(sent>=nextReport || sent==size) {
                log.line("DATA "+sent+"/"+size);
                nextReport=sent+1024*1024;
            }
        }
        log.line("All bytes sent; waiting for final OKAY");
        response("OKAY");
        log.line("PASS: RAM upload accepted. bytes="+sent+" partial writes="+partial+" elapsed_ms="+((System.nanoTime()-begin)/1000000));
        log.line("No boot or flash command sent.");
    }
}
