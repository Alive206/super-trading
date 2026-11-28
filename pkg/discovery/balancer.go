package discovery

import "sync/atomic"

// Balancer 缓存 etcd 回调给出的最新地址列表，并按轮询返回地址。
// 地址列表由 Update 原子替换，Next 无锁读取。
type Balancer struct {
	addrs atomic.Pointer[[]string]
	next  atomic.Uint64
}

func NewBalancer() *Balancer {
	return &Balancer{}
}

// Update 原子替换地址列表。传入的切片会被复制。
func (b *Balancer) Update(addrs []string) {
	cp := append([]string(nil), addrs...)
	b.addrs.Store(&cp)
}

// Next 按轮询返回下一个地址。没有可用地址时 ok 为 false。
func (b *Balancer) Next() (addr string, ok bool) {
	list := b.addrs.Load()
	if list == nil || len(*list) == 0 {
		return "", false
	}
	i := b.next.Add(1) - 1
	return (*list)[i%uint64(len(*list))], true
}
