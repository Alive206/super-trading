package config

import "github.com/zeromicro/go-zero/rest"

type Config struct {
	rest.RestConf
	DSN          string
	ConfigSecret string
	// InternalSecret 与 traefik、iam、agent、ingest 共享。所有 /internal/* 请求必须携带。
	InternalSecret string
	Etcd           EtcdConf
}

type EtcdConf struct {
	Endpoints []string
	Key       string
	Advertise string
}
