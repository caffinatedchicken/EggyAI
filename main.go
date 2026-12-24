// EggyAI: throw in a few words, get a scene, make it better, keep it, remember it.
package main

import (
	_ "embed"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"sync"
	"time"
)

const version = "0.1.0"

//go:embed index.html
var page []byte

type App struct {
	mu  sync.Mutex
	dir string
	s   State
}

func (a *App) file() string { return filepath.Join(a.dir, "samling.json") }

// save must be called with the lock held.
func (a *App) save() error {
	b, e := json.MarshalIndent(a.s, "", " ")
	if e == nil {
		e = writeFile(a.file(), b)
	}
	if e != nil {
		log.Println("Kunne ikke gemme:", e)
		return errors.New("Det kunne ikke gemmes på disken.")
	}
	return nil
}

type request struct {
	ID     int      `json:"id"`
	Who    []string `json:"who"`
	Idea   string   `json:"idea"`
	Text   string   `json:"text"`
	Change string   `json:"change"`
	Title  string   `json:"title"`
	What   string   `json:"what"`
	File   string   `json:"file"`
	Model  string   `json:"model"`
	Addr   string   `json:"address"`
	Lines  int      `json:"lines"`
	On     bool     `json:"on"`
	Memory bool     `json:"memory"`
}

func (a *App) cast(who []string) ([]Figure, []string) {
	var out []Figure
	names := []string{}
	for _, f := range figures(a.dir) {
		if shares([]string{f.Name}, who) > 0 {
			out = append(out, f)
			names = append(names, f.Name)
		}
	}
	return out, names
}

func (a *App) brain(model string) (Brain, string, error) {
	a.mu.Lock()
	addr, old := a.s.Address, a.s.Model
	a.mu.Unlock()
	b, e := findBrain(addr)
	if e != nil {
		return b, "", e
	}
	if model == "" {
		model = old
	}
	if !slices.Contains(b.Models, model) {
		if len(b.Models) == 0 {
			return b, "", errors.New("Hjernen er tændt, men der er ingen model i den.")
		}
		model = b.Models[0]
	}
	return b, model, nil
}

// write makes a new scene, or changes the one on the table.
func (a *App) write(w http.ResponseWriter, r *http.Request, q request) {
	say := func(kind, text string) {
		json.NewEncoder(w).Encode(map[string]string{kind: text})
		if f, ok := w.(http.Flusher); ok {
			f.Flush()
		}
	}
	w.Header().Set("Content-Type", "application/x-ndjson")
	figs, names := a.cast(q.Who)
	if len(figs) == 0 {
		say("error", "Vælg mindst én, der skal være med.")
		return
	}
	if len(figs) > 5 {
		say("error", "Højst fem ad gangen. Ellers snakker de alle sammen, og ingen siger noget.")
		return
	}
	if len(q.Idea)+len(q.Change) > 4000 || len(q.Text) > 20000 {
		say("error", "Det er for langt.")
		return
	}
	b, model, e := a.brain(q.Model)
	if e != nil {
		say("error", e.Error())
		return
	}
	a.mu.Lock()
	a.s.Model = model
	var mem []Memory
	if q.Memory {
		mem = recall(a.s.Memories, names, 4)
		for _, m := range mem {
			for i := range a.s.Memories {
				if a.s.Memories[i].ID == m.ID {
					a.s.Memories[i].Used++
				}
			}
		}
	}
	examples := teach(a.s.Scripts, names, 2)
	a.save()
	a.mu.Unlock()
	if q.Lines < 4 || q.Lines > 40 {
		q.Lines = 14
	}
	if strings.TrimSpace(q.Idea) == "" {
		q.Idea = "Find selv på noget. Noget helt almindeligt går galt."
	}
	system, user := buildPrompt(figs, mem, examples, q.Idea, q.Lines)
	if strings.TrimSpace(q.Change) != "" && strings.TrimSpace(q.Text) != "" {
		user = "Her er en scene:\n\n" + q.Text + "\n\nSkriv hele scenen igen med denne rettelse, og lad resten være, som det er:\n" + q.Change
	}
	raw, e := b.ask(r.Context(), model, system, user, 0.8, func(s string) { say("piece", s) })
	if e != nil {
		say("error", e.Error())
		return
	}
	say("text", clean(raw, names))
}

func (a *App) act(r *http.Request, what string, q request) (any, error) {
	switch what {
	case "tjek":
		_, names := a.cast(q.Who)
		n, odd := check(q.Text, names)
		return map[string]any{"lines": n, "odd": odd}, nil
	case "husk": // suggest only; the user decides what is kept
		_, names := a.cast(q.Who)
		b, model, e := a.brain(q.Model)
		if e != nil {
			return nil, e
		}
		system, user := memoryPrompt(q.Text, names)
		raw, e := b.ask(r.Context(), model, system, user, 0.2, nil)
		if e != nil {
			return nil, e
		}
		return map[string]any{"found": readMemories(raw, names)}, nil
	case "figur":
		n, e := figureName(q.Text)
		if e != nil {
			return nil, e
		}
		if len(q.Text) > 20000 {
			return nil, errors.New("Den er for lang.")
		}
		file := ""
		for _, f := range figures(a.dir) {
			if f.File == q.File {
				file = f.File
			} else if strings.EqualFold(f.Name, n) {
				return nil, errors.New("Der er allerede en, der hedder " + f.Name + ".")
			}
		}
		if file == "" {
			file = fileName(n)
			if _, e := os.Stat(filepath.Join(a.dir, "figurer", file)); e == nil {
				return nil, errors.New("Navnet ligner en, der er der i forvejen. Vælg et andet.")
			}
		}
		return map[string]string{"ok": n + " er på holdet."}, writeFile(filepath.Join(a.dir, "figurer", file), []byte(q.Text))
	case "fyr":
		for _, f := range figures(a.dir) {
			if f.File == q.File {
				return map[string]string{"ok": f.Name + " har pakket sin taske."}, os.Remove(filepath.Join(a.dir, "figurer", f.File))
			}
		}
		return nil, errors.New("Den var allerede væk.")
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	msg := map[string]any{"ok": ""}
	switch what {
	case "gem":
		if strings.TrimSpace(q.Text) == "" {
			return nil, errors.New("Der er ikke noget at gemme.")
		}
		if len(q.Text) > 100000 {
			return nil, errors.New("Den er for lang.")
		}
		t := strings.TrimSpace(q.Title)
		if t == "" {
			t = strings.Join(strings.Fields(q.Idea), " ")
		}
		if t == "" {
			t = "Uden navn"
		}
		if x := []rune(t); len(x) > 80 {
			t = string(x[:80])
		}
		for i := range a.s.Scripts {
			if s := &a.s.Scripts[i]; q.ID != 0 && s.ID == q.ID {
				s.Title, s.Idea, s.Who, s.Text, s.School = t, q.Idea, q.Who, q.Text, false
				return map[string]any{"ok": "Gemt.", "id": s.ID}, a.save()
			}
		}
		s := Script{ID: a.s.id(), Title: t, Idea: q.Idea, Who: q.Who, Text: q.Text, At: time.Now()}
		a.s.Scripts = append(a.s.Scripts, s)
		return map[string]any{"ok": "Lagt i samlingen.", "id": s.ID}, a.save()
	case "god":
		for i := range a.s.Scripts {
			if a.s.Scripts[i].ID == q.ID {
				a.s.Scripts[i].Good = q.On
			}
		}
		if q.On {
			msg["ok"] = "Den lærer de af næste gang."
		}
	case "minde":
		w := strings.TrimSpace(q.What)
		if w == "" || len([]rune(w)) > 300 {
			return nil, errors.New("Skriv kort, hvad der skete.")
		}
		_, names := a.cast(q.Who)
		if len(names) == 0 {
			return nil, errors.New("Nogen skal have været der.")
		}
		a.s.Memories = append(a.s.Memories, Memory{ID: a.s.id(), What: w, Who: names, Open: q.On, At: time.Now()})
		msg["ok"] = "Det glemmer de ikke."
	case "luk":
		for i := range a.s.Memories {
			if a.s.Memories[i].ID == q.ID {
				a.s.Memories[i].Open = q.On
			}
		}
	case "slet":
		a.s.Scripts = slices.DeleteFunc(a.s.Scripts, func(x Script) bool { return x.ID == q.ID })
		a.s.Memories = slices.DeleteFunc(a.s.Memories, func(x Memory) bool { return x.ID == q.ID })
		msg["ok"] = "Væk."
	case "adresse":
		q.Addr = strings.TrimSpace(q.Addr)
		if q.Addr != "" {
			if e := goodAddress(q.Addr); e != nil {
				return nil, e
			}
		}
		a.s.Address = q.Addr
		msg["ok"] = "Gemt."
	default:
		return nil, errors.New("Det kender jeg ikke.")
	}
	return msg, a.save()
}

func (a *App) handler(host string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(page)
	})
	send := func(w http.ResponseWriter, code int, v any) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(code)
		json.NewEncoder(w).Encode(v)
	}
	mux.HandleFunc("GET /api/state", func(w http.ResponseWriter, r *http.Request) {
		f := figures(a.dir)
		a.mu.Lock()
		b, _ := json.Marshal(map[string]any{"state": a.s, "figures": f, "moods": moods, "version": version, "folder": a.dir})
		a.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		w.Write(b)
	})
	mux.HandleFunc("GET /api/hjerne", func(w http.ResponseWriter, r *http.Request) {
		b, m, e := a.brain("")
		if e != nil {
			send(w, 200, map[string]string{"error": e.Error()})
			return
		}
		send(w, 200, map[string]any{"address": b.Address, "models": b.Models, "model": m, "ollama": b.Ollama})
	})
	mux.HandleFunc("POST /api/{what}", func(w http.ResponseWriter, r *http.Request) {
		var q request
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&q) != nil {
			send(w, 400, map[string]string{"error": "Forkert format."})
			return
		}
		if r.PathValue("what") == "skriv" {
			a.write(w, r, q)
			return
		}
		v, e := a.act(r, r.PathValue("what"), q)
		if e != nil {
			send(w, 422, map[string]string{"error": e.Error()})
			return
		}
		send(w, 200, v)
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Only this computer, only our own page.
		if r.Host != host || r.Method != "GET" && (r.Header.Get("X-Eggy") != "1" || r.Header.Get("Origin") != "http://"+host) {
			http.Error(w, "Nej.", 403)
			return
		}
		h := w.Header()
		h.Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Cache-Control", "no-store")
		mux.ServeHTTP(w, r)
	})
}

func openBrowser(u string) {
	switch runtime.GOOS {
	case "windows":
		exec.Command("rundll32", "url.dll,FileProtocolHandler", u).Start()
	case "darwin":
		exec.Command("open", u).Start()
	default:
		exec.Command("xdg-open", u).Start()
	}
}

func main() {
	port := flag.Int("port", 3691, "port på denne computer")
	quiet := flag.Bool("stille", false, "åbn ikke browseren")
	flag.Parse()
	host := fmt.Sprintf("127.0.0.1:%d", *port)
	ln, e := net.Listen("tcp", host)
	if e != nil {
		fmt.Println("Den kører nok allerede på http://" + host)
		if !*quiet {
			openBrowser("http://" + host)
		}
		time.Sleep(4 * time.Second)
		return
	}
	a := &App{dir: dataDir(), s: State{Scripts: []Script{}, Memories: []Memory{}}}
	if e = putDefaults(a.dir); e == nil {
		if _, no := os.Stat(a.file()); os.IsNotExist(no) {
			school(&a.s)
			e = a.save()
		} else {
			e = readJSON(a.file(), &a.s)
		}
	}
	if e != nil {
		fmt.Println("Samlingen kunne ikke læses, og den bliver ikke rørt:", a.file(), "\n", e)
		time.Sleep(20 * time.Second)
		return
	}
	fmt.Printf("EggyAI %s\nPlotteriet er åbent: http://%s\nSamlingen ligger i: %s\nLuk vinduet for at lukke.\n", version, host, a.dir)
	if !*quiet {
		openBrowser("http://" + host)
	}
	log.Fatal((&http.Server{Handler: a.handler(host), ReadHeaderTimeout: 5 * time.Second}).Serve(ln))
}
