package link.ad5x;

/** Linearizes credential writes with invalidation, including slow Keystore mutations. */
public final class SessionFence {
    public interface Mutation { void run() throws Exception; }
    private long generation;
    public synchronized long begin() { return ++generation; }
    public synchronized boolean current(long expected) { return generation == expected; }
    public synchronized boolean commit(long expected, Mutation mutation) throws Exception {
        if (generation != expected) return false;
        mutation.run();
        return true;
    }
    public synchronized void invalidate(Mutation mutation) throws Exception {
        ++generation;
        mutation.run();
    }
}
