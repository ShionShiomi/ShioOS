package shio.usbprobe;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.usb.*;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowManager;
import android.widget.*;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final String USB_PERMISSION="shio.usbprobe.USB_PERMISSION";
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private UsbManager usb;
    private TextView log;
    private Spinner chunks;
    private Button small, medium, large, scan;
    private Candidate pending;
    private int pendingSize, pendingChunk;
    private boolean busy, closed;
    private static final class Candidate {
        final UsbDevice dev;
        final UsbInterface intf;
        final UsbEndpoint in,out;
        Candidate(UsbDevice d,UsbInterface i,UsbEndpoint a,UsbEndpoint b) { dev=d;intf=i;in=a;out=b; }
    }

    private final BroadcastReceiver permission=new BroadcastReceiver() {
        @Override public void onReceive(Context c,Intent i) {
            if(!USB_PERMISSION.equals(i.getAction()) || pending==null || closed) return;
            Candidate p=pending;
            pending=null;
            if(usb.hasPermission(p.dev)) execute(p,pendingSize,pendingChunk);
            else { line("USB 权限未授予。"); state(false); }
        }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        usb=(UsbManager)getSystemService(USB_SERVICE);
        LinearLayout root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16),dp(16),dp(16),dp(8));
        root.setOnApplyWindowInsetsListener((v,insets)->{
            v.setPadding(dp(16)+insets.getSystemWindowInsetLeft(),dp(16)+insets.getSystemWindowInsetTop(),dp(16)+insets.getSystemWindowInsetRight(),dp(8)+insets.getSystemWindowInsetBottom());
            return insets;
        });
        TextView title=new TextView(this);
        title.setText("Shio USB 传输诊断");title.setTextSize(24);root.addView(title);
        TextView info=new TextView(this);
        info.setText("仅 YLP / canoe 引导加载程序 Fastboot。合成数据上传到 RAM，不启动、不刷写。先关闭 Dioxamine。\n发生错误后拔插线再试；不要在失败的会话中继续。");
        root.addView(info);
        chunks=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,new String[]{"每次 512 字节","每次 4096 字节","每次 16384 字节"});
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        chunks.setAdapter(adapter);root.addView(chunks);
        scan=button(root,"扫描已连接 Fastboot",()->{log.setText(""); candidates(true);});
        small=button(root,"上传 4 KiB（建议先试）",()->start(4096));
        medium=button(root,"上传 1 MiB",()->start(1048576));
        large=button(root,"上传 25,710,592 B（M38 同尺寸）",()->start(25710592));
        button(root,"复制诊断日志",()->{
            ClipboardManager cb=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
            cb.setPrimaryClip(ClipData.newPlainText("Shio USB probe",log.getText()));
            Toast.makeText(this,"日志已复制",Toast.LENGTH_SHORT).show();
        });
        ScrollView scroll=new ScrollView(this);
        log=new TextView(this);log.setTextSize(13);log.setTextIsSelectable(true);
        scroll.addView(log);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        setContentView(root);
        IntentFilter filter=new IntentFilter(USB_PERMISSION);
        if(Build.VERSION.SDK_INT>=33) registerReceiver(permission,filter,Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(permission,filter);
        line("请连接处于 FASTBOOT&RESCUE MODE 的平板，选择分块大小。");
    }
    private int dp(int n){return (int)(n*getResources().getDisplayMetrics().density+0.5f);}
    private Button button(LinearLayout l,String name,Runnable r) {
        Button b=new Button(this);b.setText(name);b.setAllCaps(false);b.setOnClickListener(v->r.run());l.addView(b);return b;
    }
    private void line(String s) { runOnUiThread(()->{if(!closed){log.append(s+"\n");((ScrollView)log.getParent()).post(()->((ScrollView)log.getParent()).fullScroll(ScrollView.FOCUS_DOWN));}}); }
    private void state(boolean on) { busy=on; for(Button b:new Button[]{scan,small,medium,large})b.setEnabled(!on);chunks.setEnabled(!on); }

    private ArrayList<Candidate> candidates(boolean print) {
        ArrayList<Candidate> results=new ArrayList<>();
        if(usb==null) {line("USB 服务不可用");return results;}
        for(UsbDevice d:usb.getDeviceList().values()) {
            if(print) line(String.format(Locale.ROOT,"USB %04x:%04x interfaces=%d",d.getVendorId(),d.getProductId(),d.getInterfaceCount()));
            for(int n=0;n<d.getInterfaceCount();n++) {
                UsbInterface i=d.getInterface(n);
                if(i.getInterfaceClass()!=255 || i.getInterfaceSubclass()!=66 || i.getInterfaceProtocol()!=3) continue;
                UsbEndpoint in=null,out=null;
                for(int ep=0;ep<i.getEndpointCount();ep++) {
                    UsbEndpoint e=i.getEndpoint(ep);
                    if(e.getType()!=UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
                    if(e.getDirection()==UsbConstants.USB_DIR_IN) in=e;else if(e.getDirection()==UsbConstants.USB_DIR_OUT) out=e;
                }
                if(in!=null&&out!=null) {
                    results.add(new Candidate(d,i,in,out));
                    if(print) line("Fastboot interface; IN packet="+in.getMaxPacketSize()+" OUT packet="+out.getMaxPacketSize());
                }
            }
        }
        if(print) line("Fastboot interfaces="+results.size());
        return results;
    }

    private void start(int size) {
        if(busy) return;
        log.setText("");
        ArrayList<Candidate> found=candidates(true);
        if(found.size()!=1){line("需要恰好一个 Fastboot 接口。");return;}
        Candidate p=found.get(0);
        int chunk=new int[]{512,4096,16384}[chunks.getSelectedItemPosition()];
        state(true);
        if(usb.hasPermission(p.dev)) execute(p,size,chunk);
        else {
            pending=p;pendingSize=size;pendingChunk=chunk;
            Intent i=new Intent(USB_PERMISSION).setPackage(getPackageName());
            int flags=PendingIntent.FLAG_UPDATE_CURRENT;
            if(Build.VERSION.SDK_INT>=31) flags|=PendingIntent.FLAG_IMMUTABLE;
            try {usb.requestPermission(p.dev,PendingIntent.getBroadcast(this,0,i,flags));}
            catch(RuntimeException ex){pending=null;state(false);line("USB 权限请求失败");}
        }
    }

    private void execute(Candidate p,int size,int chunk) {
        worker.submit(()->{
            UsbDeviceConnection conn=null;
            boolean claimed=false;
            try {
                line("Start bytes="+size+" chunk="+chunk+" timeout=10000 ms");
                conn=usb.openDevice(p.dev);
                if(conn==null){line("openDevice failed");return;}
                if(!(claimed=conn.claimInterface(p.intf,false))) {line("claimInterface failed; 请关闭其他 Fastboot 应用");return;}
                final UsbDeviceConnection c=conn;
                Protocol.Transport t=new Protocol.Transport() {
                    public int write(byte[] b,int o,int n){return Thread.currentThread().isInterrupted()?-1:c.bulkTransfer(p.out,b,o,n,10000);}
                    public int read(byte[] b){return Thread.currentThread().isInterrupted()?-1:c.bulkTransfer(p.in,b,b.length,10000);}
                };
                new Protocol(t,this::line).run(size,chunk);
            } catch(Exception e) {
                line("FAIL: "+(e instanceof java.io.IOException?e.getMessage():e.getClass().getSimpleName()));
                line("拔插后重新检测。未发送 boot/flash。");
            } finally {
                if(conn!=null) {if(claimed)conn.releaseInterface(p.intf);conn.close();}
                runOnUiThread(()->{if(!closed)state(false);});
            }
        });
    }

    @Override protected void onDestroy(){closed=true;unregisterReceiver(permission);worker.shutdownNow();super.onDestroy();}
}
