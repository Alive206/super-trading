package discovery

import (
	"github.com/zeromicro/go-zero/core/discov"
)

type Registrar struct{ pub *discov.Publisher }

func NewRegistrar(endpoints []string, key, addr string) *Registrar {
	return &Registrar{pub: discov.NewPublisher(endpoints, key, addr)}
}

func (r *Registrar) Start() error { return r.pub.KeepAlive() }
func (r *Registrar) Stop()        { r.pub.Stop() }

// Watch 监听 key 下所有健康实例，回调返回最新地址列表。
func Watch(endpoints []string, key string, onChange func([]string)) error {
	sub, err := discov.NewSubscriber(endpoints, key)
	if err != nil {
		return err
	}
	sub.AddListener(func() { onChange(sub.Values()) })
	onChange(sub.Values())
	return nil
}
