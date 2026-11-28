package config

import "github.com/zeromicro/go-zero/rest"

type Config struct {
	rest.RestConf
	DSN  string
	Auth AuthConf
	// InternalSecret 与 traefik 及下游服务共享。调用 iam 的 /internal/* 必须携带。
	InternalSecret string
	Etcd           EtcdConf
}

type AuthConf struct {
	AccessSecret string
	AccessExpire int64
}

type EtcdConf struct {
	Endpoints []string
	Key       string
	Advertise string
}
