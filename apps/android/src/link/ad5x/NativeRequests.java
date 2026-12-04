package link.ad5x;

import java.util.*;
import java.util.concurrent.*;

/** Session-bound, bounded native work. Deadlines start before entering the worker queue. */
public final class NativeRequests implements AutoCloseable {
    public interface Work { Transport.Result run(Transport.Call call) throws Exception; }
    public interface Reply { void send(Transport.Result result, String error); }
    private final ThreadPoolExecutor workers;
    private final ScheduledThreadPoolExecutor clock = new ScheduledThreadPoolExecutor(2, r -> {
        Thread t=new Thread(r,"ad5x-deadline");t.setDaemon(true);return t;
    });
    private final Map<Integer,Entry> pending=new HashMap<>();
    private String session="";
    private boolean closed;
    private static final class Entry {
        final Transport.Call call;
        final Reply reply;
        FutureTask<Void> future;
        ScheduledFuture<?> timer;
        Entry(long timeout, Reply reply) {this.call=new Transport.Call(timeout);this.reply=reply;}
    }
    public NativeRequests(ThreadPoolExecutor workers) {this.workers=workers;clock.setRemoveOnCancelPolicy(true);}
    public String newSession() {
        endSession();
        synchronized(this) {if(closed)return "";session=UUID.randomUUID().toString();return session;}
    }
    public void endSession() {
        List<Entry> old;
        synchronized(this) {
            session="";old=new ArrayList<>(pending.values());pending.clear();
            for(Entry e:old)stop(e);
        }
        for(Entry e:old)e.call.cancel();
    }
    public synchronized boolean current(String identity) {return !closed&&!session.isEmpty()&&session.equals(identity);}
    public synchronized int pendingCount() {return pending.size();}
    public synchronized void submit(String identity,int id,long timeout,Work work,Reply reply) {
        if(!current(identity)||id<=0||pending.containsKey(id))return;
        Entry e=new Entry(timeout,reply);
        e.future=new FutureTask<>(() -> {
            try {e.call.check();complete(identity,id,e,work.run(e.call),null);}
            catch(Exception failure){complete(identity,id,e,null,"Connection failed or native deadline exceeded.");}
            return null;
        });
        pending.put(id,e);
        e.timer=clock.schedule(() -> expire(identity,id,e),Math.max(1,timeout),TimeUnit.MILLISECONDS);
        try {workers.execute(e.future);}
        catch(RejectedExecutionException full) {complete(identity,id,e,null,"Too many requests. Please retry.");}
    }
    private synchronized void complete(String identity,int id,Entry e,Transport.Result result,String error) {
        if(!current(identity)||pending.get(id)!=e)return;
        pending.remove(id);e.timer.cancel(false);
        e.reply.send(result,error);
    }
    private void stop(Entry e) {
        if(e.timer!=null)e.timer.cancel(false);
        e.future.cancel(true);workers.remove(e.future);
    }
    private void expire(String identity,int id,Entry e) {
        synchronized(this) {
            if(!current(identity)||pending.get(id)!=e)return;
            pending.remove(id);stop(e);
            e.reply.send(null,"Native request timed out.");
        }
        e.call.cancel();
    }
    public void cancel(String identity,int id) {
        Entry e;
        synchronized(this) {if(!current(identity))return;e=pending.remove(id);if(e==null)return;stop(e);}
        e.call.cancel();
    }
    @Override public void close() {
        synchronized(this){closed=true;}
        endSession();clock.shutdownNow();
    }
}
