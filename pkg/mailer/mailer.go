// Package mailer delivers plain text messages using deployment-owned SMTP settings.
package mailer

import (
	"context"
	"crypto/tls"
	"fmt"
	"mime"
	"net"
	"net/mail"
	"net/smtp"
	"os"
	"strings"
	"time"
)

type Sender struct{ Host, Port, Username, Password, From, PublicURL string }

func FromEnv() *Sender {
	port := os.Getenv("ST_SMTP_PORT")
	if port == "" {
		port = "587"
	}
	return &Sender{Host: os.Getenv("ST_SMTP_HOST"), Port: port,
		Username: os.Getenv("ST_SMTP_USERNAME"), Password: os.Getenv("ST_SMTP_PASSWORD"),
		From: os.Getenv("ST_SMTP_FROM"), PublicURL: strings.TrimRight(os.Getenv("ST_PUBLIC_URL"), "/")}
}

func (s *Sender) Available() bool { return s.Host != "" && s.From != "" && s.PublicURL != "" }

func (s *Sender) Send(ctx context.Context, to, subject, body, id string) error {
	from, err := mail.ParseAddress(s.From)
	if err != nil {
		return fmt.Errorf("invalid SMTP sender")
	}
	recipient, err := mail.ParseAddress(to)
	if err != nil {
		return fmt.Errorf("invalid recipient")
	}
	if strings.ContainsAny(subject+id, "\r\n") {
		return fmt.Errorf("invalid mail header")
	}
	dialer := net.Dialer{Timeout: 8 * time.Second}
	conn, err := dialer.DialContext(ctx, "tcp", net.JoinHostPort(s.Host, s.Port))
	if err != nil {
		return err
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(15 * time.Second))
	if s.Port == "465" {
		t := tls.Client(conn, &tls.Config{ServerName: s.Host, MinVersion: tls.VersionTLS12})
		if err = t.HandshakeContext(ctx); err != nil {
			return err
		}
		conn = t
	}
	c, err := smtp.NewClient(conn, s.Host)
	if err != nil {
		return err
	}
	defer c.Close()
	if s.Port != "465" {
		if ok, _ := c.Extension("STARTTLS"); !ok {
			return fmt.Errorf("SMTP requires TLS")
		}
		if err = c.StartTLS(&tls.Config{ServerName: s.Host, MinVersion: tls.VersionTLS12}); err != nil {
			return err
		}
	}
	if s.Username != "" {
		if err = c.Auth(smtp.PlainAuth("", s.Username, s.Password, s.Host)); err != nil {
			return err
		}
	}
	if err = c.Mail(from.Address); err != nil {
		return err
	}
	if err = c.Rcpt(recipient.Address); err != nil {
		return err
	}
	w, err := c.Data()
	if err != nil {
		return err
	}
	_, err = fmt.Fprintf(w, "From: %s\r\nTo: %s\r\nSubject: %s\r\nMessage-ID: <%s@super-trading>\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n%s", from.String(), recipient.String(), mime.QEncoding.Encode("UTF-8", subject), id, body)
	if err != nil {
		return err
	}
	if err = w.Close(); err != nil {
		return err
	}
	return c.Quit()
}
