package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func app(t *testing.T) *App {
	a := &App{dir: t.TempDir()}
	if e := putDefaults(a.dir); e != nil {
		t.Fatal(e)
	}
	return a
}

func TestCast(t *testing.T) {
	a := app(t)
	if f := figures(a.dir); len(f) != 7 {
		t.Fatal(len(f))
	}
	if _, n := a.cast([]string{"grog"}); len(n) != 1 || n[0] != "Grog" {
		t.Fatal("Evil Grog must not come along", n)
	}
	for _, x := range []string{"../../ond", "CON", "Åse Ø", "🐔"} {
		if _, e := a.act(nil, "figur", request{Text: "navn: " + x + "\nhvem: x"}); e != nil {
			t.Fatal(x, e)
		}
	}
	es, _ := os.ReadDir(filepath.Dir(a.dir))
	if len(es) != 1 || len(figures(a.dir)) != 11 {
		t.Fatal("a file landed outside, or is missing", es, len(figures(a.dir)))
	}
	if _, e := a.act(nil, "figur", request{Text: "navn: GROG"}); e == nil {
		t.Fatal("two of the same name")
	}
	if _, e := a.act(nil, "fyr", request{File: "../samling.json"}); e == nil {
		t.Fatal("must only fire characters")
	}
}

func TestClean(t *testing.T) {
	names := []string{"Grog", "Evil Grog", "Nørden"}
	in := "<think>hmm</think>\n```\n**Grog** (meget sur!): DER VÆRE FEMTEN-\n\nevil grog: Ben er for de svage: altid.\n(Pause)\n[pause 1,5]\n[noget vælter]\nNØRDEN [hvisker]: ... 1992.\nBuddet (træt): Hvem betaler?\nog så gik de hjem\n```"
	want := "GROG (sur): DER VÆRE FEMTEN-\nEVIL GROG (rolig): Ben er for de svage: altid.\n[pause 2]\n[pause 1.5]\n[lyd: noget vælter]\nNØRDEN (hvisker): ... 1992.\nBuddet (træt): Hvem betaler?\nog så gik de hjem"
	got := clean(in, names)
	if got != want {
		t.Fatalf("%s", got)
	}
	if clean(got, names) != got {
		t.Fatal("cleaning twice must change nothing")
	}
	if n, odd := check(got, names); n != 3 || len(odd) != 2 {
		t.Fatal(n, odd)
	}
}

func TestSchool(t *testing.T) {
	var s State
	school(&s)
	a := app(t)
	if len(s.Scripts) != 7 {
		t.Fatal(len(s.Scripts))
	}
	for _, x := range s.Scripts {
		_, names := a.cast(x.Who)
		n, odd := check(x.Text, names)
		if len(names) != len(x.Who) || n < 6 || len(odd) > 0 || clean(x.Text, names) != x.Text {
			t.Error(x.Title, names, n, odd)
		}
	}
	s.Scripts = append(s.Scripts, Script{Who: []string{"Grog"}, Text: "MIN EGEN", Good: true})
	if got := teach(s.Scripts, []string{"Grog", "Throg"}, 2); len(got) != 2 || got[0] != "MIN EGEN" {
		t.Error("the user's own scene must come first", got)
	}
	if got := teach(s.Scripts, []string{"Helt ny"}, 2); len(got) != 2 {
		t.Error("a new character learns the tone too")
	}
}

func TestNoises(t *testing.T) {
	got := clean("LYDEN: En kasse falder.\nGROG (sur): Hvad er -\nGROG (sur): Det er okay ...\nGROG (sur): Grog-...-", []string{"Grog"})
	if !strings.HasPrefix(got, "[lyd: En kasse falder.]\nGROG (sur): Hvad er-\nGROG (sur): Det er okay ...\n") {
		t.Fatal(got)
	}
}

func TestRecallOnlyThoseWhoWereThere(t *testing.T) {
	now := time.Now()
	ms := []Memory{{ID: 1, What: "a", Who: []string{"Brian"}, Open: true}, {ID: 2, What: "b", Who: []string{"Grog"}, At: now}, {ID: 3, What: "c", Who: []string{"Grog", "Throg"}, Open: true, Used: 9}, {ID: 4, What: "d", Who: []string{"Evil Grog"}, Open: true}, {ID: 5, Who: []string{"Grog"}, Used: 3, At: now}}
	got := fmt.Sprint(func() (o []int) {
		for _, m := range recall(ms, []string{"Grog", "Throg"}, 2) {
			o = append(o, m.ID)
		}
		return
	}())
	if got != "[3 2]" {
		t.Fatal(got)
	}
}

func TestReadMemories(t *testing.T) {
	n := []string{"Grog", "Throg"}
	got := readMemories("Her er de:\n```json\n{\"minder\":[{\"hvad\":\"Grog bestilte pizza\",\"hvem\":[\"grog\",\"Brian\"],\"åben\":true},{\"hvad\":\"x\",\"hvem\":[\"Ingen\"]},{\"hvad\":\"\",\"hvem\":[\"Grog\"]}]}```", n)
	if len(got) != 1 || !got[0].Open || fmt.Sprint(got[0].Who) != "[Grog]" {
		t.Fatal(got)
	}
	if len(readMemories("nej", n)) != 0 || len(readMemories("}{", n)) != 0 {
		t.Fatal()
	}
}

// A pretend brain, in both dialects.
func TestWholeRound(t *testing.T) {
	for _, ollama := range []bool{true, false} {
		var sys string
		refused := false
		sv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			switch r.URL.Path {
			case "/api/tags":
				if !ollama {
					w.WriteHeader(404)
					return
				}
				w.Write([]byte(`{"models":[{"name":"nomic-embed"},{"name":"qwen"}]}`))
			case "/v1/models":
				w.Write([]byte(`{"data":[{"id":"qwen"}]}`))
			default:
				var b map[string]any
				json.NewDecoder(r.Body).Decode(&b)
				if b["think"] != nil || b["reasoning_effort"] != nil {
					refused = true
					w.WriteHeader(400)
					return
				}
				sys = b["messages"].([]any)[0].(map[string]any)["content"].(string)
				for _, s := range []string{"Grog (sur): GROG ", "IKKE DUM!\\n[pause 3]"} {
					if ollama {
						fmt.Fprintf(w, "{\"message\":{\"content\":\"%s\"}}\n", s)
					} else {
						fmt.Fprintf(w, "data: {\"choices\":[{\"delta\":{\"content\":\"%s\"}}]}\n\n", s)
					}
				}
				if !ollama {
					w.Write([]byte("data: [DONE]\n"))
				}
			}
		}))
		a := app(t)
		a.s.Address = sv.URL
		a.s.Memories = []Memory{{ID: 1, What: "Grog bestilte 100 pizzaer", Who: []string{"Grog"}, Open: true}, {ID: 2, What: "Brians hemmelighed", Who: []string{"Brian"}}}
		a.s.Scripts = []Script{{ID: 3, Who: []string{"Grog"}, Text: "GROG (glad): DEN GODE", Good: true}, {ID: 4, Who: []string{"Grog"}, Text: "DEN DÅRLIGE"}}
		h := a.handler("127.0.0.1:3691")
		r := httptest.NewRequest("POST", "http://127.0.0.1:3691/api/skriv", strings.NewReader(`{"who":["Grog"],"idea":"te","memory":true}`))
		r.Header.Set("X-Eggy", "1")
		r.Header.Set("Origin", "http://127.0.0.1:3691")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if !refused || !strings.Contains(w.Body.String(), `{"text":"GROG (sur): GROG IKKE DUM!\n[pause 3]"}`) {
			t.Fatal(ollama, w.Body.String())
		}
		if !strings.Contains(sys, "100 pizzaer") || strings.Contains(sys, "Brians") || !strings.Contains(sys, "DEN GODE") || strings.Contains(sys, "DÅRLIGE") {
			t.Fatal(sys)
		}
		if a.s.Memories[0].Used != 1 || a.s.Memories[1].Used != 0 {
			t.Fatal(a.s.Memories)
		}
		sv.Close()
	}
}

func TestOnlyOwnPage(t *testing.T) {
	h := app(t).handler("127.0.0.1:3691")
	for _, c := range []struct{ host, origin, x string }{{"evil.example", "http://127.0.0.1:3691", "1"}, {"127.0.0.1:3691", "https://evil.example", "1"}, {"127.0.0.1:3691", "http://127.0.0.1:3691", ""}} {
		r := httptest.NewRequest("POST", "http://"+c.host+"/api/slet", strings.NewReader("{}"))
		r.Header.Set("Origin", c.origin)
		r.Header.Set("X-Eggy", c.x)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != 403 {
			t.Error(c, w.Code)
		}
	}
}
