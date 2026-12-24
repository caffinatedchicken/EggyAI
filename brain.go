package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// The brain is a language model the user runs: Ollama or LM Studio. Nothing is
// downloaded, and nothing is sent anywhere but the address below.
type Brain struct {
	Address string
	Ollama  bool
	Models  []string
}

var lookIn = []string{"http://127.0.0.1:11434", "http://127.0.0.1:1234"}

var errNoBrain = errors.New("Der er ingen hjerne tændt. Start Ollama eller LM Studio, og prøv igen.")

func goodAddress(s string) error {
	u, e := url.Parse(s)
	if e != nil || u.Scheme != "http" && u.Scheme != "https" || u.Host == "" {
		return errors.New("Adressen skal ligne http://127.0.0.1:11434")
	}
	return nil
}

func getJSON(u string, v any) error {
	c := http.Client{Timeout: 3 * time.Second}
	r, e := c.Get(u)
	if e != nil {
		return e
	}
	defer r.Body.Close()
	if r.StatusCode != 200 {
		return fmt.Errorf("svar %d", r.StatusCode)
	}
	return json.NewDecoder(io.LimitReader(r.Body, 4<<20)).Decode(v)
}

func findBrain(address string) (Brain, error) {
	at := lookIn
	if address != "" {
		at = []string{strings.TrimRight(address, "/")}
	}
	for _, a := range at {
		var o struct {
			Models []struct {
				Name string `json:"name"`
			} `json:"models"`
		}
		if getJSON(a+"/api/tags", &o) == nil && o.Models != nil {
			b := Brain{Address: a, Ollama: true}
			for _, m := range o.Models {
				if !strings.Contains(strings.ToLower(m.Name), "embed") {
					b.Models = append(b.Models, m.Name)
				}
			}
			return b, nil
		}
		var l struct {
			Data []struct {
				ID string `json:"id"`
			} `json:"data"`
		}
		if getJSON(a+"/v1/models", &l) == nil && l.Data != nil {
			b := Brain{Address: a}
			for _, m := range l.Data {
				if !strings.Contains(strings.ToLower(m.ID), "embed") {
					b.Models = append(b.Models, m.ID)
				}
			}
			return b, nil
		}
	}
	return Brain{}, errNoBrain
}

// ask streams the answer piece by piece to out and returns all of it.
func (b Brain) ask(ctx context.Context, model, system, user string, heat float64, out func(string)) (string, error) {
	msgs := []map[string]string{{"role": "system", "content": system}, {"role": "user", "content": user}}
	path := "/v1/chat/completions"
	body := map[string]any{"model": model, "messages": msgs, "stream": true, "temperature": heat, "max_tokens": 1800,
		"reasoning_effort": "none", "chat_template_kwargs": map[string]any{"enable_thinking": false}}
	if b.Ollama {
		path = "/api/chat"
		body = map[string]any{"model": model, "messages": msgs, "stream": true, "think": false,
			"options": map[string]any{"temperature": heat, "num_ctx": 8192, "num_predict": 1800, "repeat_penalty": 1.05}}
	}
	send := func() (*http.Response, error) {
		j, _ := json.Marshal(body)
		r, e := http.NewRequestWithContext(ctx, "POST", b.Address+path, bytes.NewReader(j))
		if e != nil {
			return nil, e
		}
		r.Header.Set("Content-Type", "application/json")
		return http.DefaultClient.Do(r)
	}
	a, e := send()
	if e == nil && a.StatusCode == 400 { // some models and programs do not know the switches for thinking
		a.Body.Close()
		delete(body, "think")
		delete(body, "reasoning_effort")
		delete(body, "chat_template_kwargs")
		a, e = send()
	}
	if e != nil {
		if ctx.Err() != nil {
			return "", ctx.Err()
		}
		return "", errNoBrain
	}
	defer a.Body.Close()
	if a.StatusCode != 200 {
		m, _ := io.ReadAll(io.LimitReader(a.Body, 400))
		return "", fmt.Errorf("Hjernen svarede med fejl %d: %s", a.StatusCode, strings.TrimSpace(string(m)))
	}
	var all strings.Builder
	sc := bufio.NewScanner(a.Body)
	sc.Buffer(make([]byte, 1<<16), 1<<22)
	for sc.Scan() {
		l := strings.TrimSpace(strings.TrimPrefix(sc.Text(), "data:"))
		if l == "" || l == "[DONE]" {
			continue
		}
		var v struct {
			Error   any `json:"error"`
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
			Choices []struct {
				Delta struct {
					Content string `json:"content"`
				} `json:"delta"`
			} `json:"choices"`
		}
		if json.Unmarshal([]byte(l), &v) != nil {
			continue
		}
		if v.Error != nil {
			return all.String(), fmt.Errorf("Hjernen siger: %v", v.Error)
		}
		s := v.Message.Content
		if len(v.Choices) > 0 {
			s += v.Choices[0].Delta.Content
		}
		if s != "" {
			all.WriteString(s)
			if out != nil {
				out(s)
			}
		}
		if all.Len() > 60000 {
			break
		}
	}
	if e := sc.Err(); e != nil {
		return all.String(), errors.New("Hjernen gik i stå midt i det hele.")
	}
	if strings.TrimSpace(reThink.ReplaceAllString(all.String(), "")) == "" {
		return "", errors.New("Hjernen sagde ingenting. Den har måske tænkt sig ihjel. Prøv igen eller vælg en anden.")
	}
	return all.String(), nil
}
