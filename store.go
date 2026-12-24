package main

import (
	"embed"
	"encoding/json"
	"errors"
	"math/rand/v2"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"
	"time"
)

//go:embed figurer/*.txt skole/*.txt
var defaults embed.FS

// Figure is one character. It lives in an ordinary text file, so it can be
// written by hand and used by other programs.
type Figure struct {
	File string `json:"file"`
	Name string `json:"name"`
	Text string `json:"text"`
}

type Script struct {
	ID     int       `json:"id"`
	Title  string    `json:"title"`
	Idea   string    `json:"idea"`
	Who    []string  `json:"who"`
	Text   string    `json:"text"`
	Good   bool      `json:"good"`
	School bool      `json:"school,omitempty"` // came with the program
	At     time.Time `json:"at"`
}

// Memory is something that happened. Only those who were there may mention it.
type Memory struct {
	ID   int       `json:"id"`
	What string    `json:"what"`
	Who  []string  `json:"who"`
	Open bool      `json:"open"`
	At   time.Time `json:"at"`
	Used int       `json:"used"`
}

type State struct {
	Next     int      `json:"next"`
	Scripts  []Script `json:"scripts"`
	Memories []Memory `json:"memories"`
	Address  string   `json:"address"`
	Model    string   `json:"model"`
}

func (s *State) id() int { s.Next++; return s.Next }

func readJSON(path string, v any) error {
	b, e := os.ReadFile(path)
	if os.IsNotExist(e) || e == nil && len(b) == 0 {
		return nil
	}
	if e != nil {
		return e
	}
	return json.Unmarshal(b, v)
}

func writeFile(path string, b []byte) error {
	if e := os.WriteFile(path+".tmp", b, 0600); e != nil {
		return e
	}
	return os.Rename(path+".tmp", path)
}

func dataDir() string {
	if exe, e := os.Executable(); e == nil {
		d := filepath.Join(filepath.Dir(exe), "eggyai-data")
		if os.MkdirAll(d, 0700) == nil {
			if f, e := os.CreateTemp(d, "x"); e == nil {
				f.Close()
				os.Remove(f.Name())
				return d
			}
		}
	}
	d, e := os.UserConfigDir()
	if e != nil {
		d = "."
	}
	d = filepath.Join(d, "EggyAI")
	os.MkdirAll(d, 0700)
	return d
}

// putDefaults gives a new user the first cast. It never touches a folder that is already there.
func putDefaults(dir string) error {
	d := filepath.Join(dir, "figurer")
	if _, e := os.Stat(d); e == nil {
		return nil
	}
	if e := os.MkdirAll(d, 0700); e != nil {
		return e
	}
	es, _ := defaults.ReadDir("figurer")
	for _, f := range es {
		b, _ := defaults.ReadFile("figurer/" + f.Name())
		if e := os.WriteFile(filepath.Join(d, f.Name()), b, 0600); e != nil {
			return e
		}
	}
	return nil
}

var reName = regexp.MustCompile(`(?im)^\s*navn\s*:\s*(.+?)\s*$`)

func figureName(text string) (string, error) {
	m := reName.FindStringSubmatch(text)
	if m == nil {
		return "", errors.New(`Der mangler en linje, hvor der står "navn: ..."`)
	}
	n := strings.TrimSpace(m[1])
	if len([]rune(n)) > 40 || strings.ContainsAny(n, `:()[]"<>`) {
		return "", errors.New("Navnet må højst være 40 tegn og ikke have tegn som : ( ) [ ]")
	}
	return n, nil
}

func fileName(name string) string {
	r := strings.NewReplacer("æ", "ae", "ø", "oe", "å", "aa", " ", "-")
	s := regexp.MustCompile(`[^a-z0-9-]+`).ReplaceAllString(r.Replace(strings.ToLower(name)), "")
	if s = strings.Trim(s, "-"); s == "" {
		s = "figur"
	}
	return "f-" + s + ".txt" // the prefix keeps clear of names Windows has reserved
}

func figures(dir string) []Figure {
	out := []Figure{}
	d := filepath.Join(dir, "figurer")
	es, _ := os.ReadDir(d)
	for _, f := range es {
		if f.IsDir() || !strings.HasSuffix(strings.ToLower(f.Name()), ".txt") {
			continue
		}
		b, e := os.ReadFile(filepath.Join(d, f.Name()))
		if e != nil || len(b) > 20000 {
			continue
		}
		t := strings.ReplaceAll(strings.TrimPrefix(string(b), "\ufeff"), "\r\n", "\n")
		if n, e := figureName(t); e == nil && !slices.ContainsFunc(out, func(x Figure) bool { return strings.EqualFold(x.Name, n) }) {
			out = append(out, Figure{f.Name(), n, t})
		}
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i].Name) < strings.ToLower(out[j].Name) })
	return out
}

func shares(a, b []string) int {
	n := 0
	for _, x := range a {
		if slices.ContainsFunc(b, func(y string) bool { return strings.EqualFold(x, y) }) {
			n++
		}
	}
	return n
}

// recall picks a few memories for these characters: unfinished business first,
// then those most of them share, then the least worn and the newest.
func recall(ms []Memory, who []string, limit int) []Memory {
	var out []Memory
	for _, m := range ms {
		if shares(m.Who, who) > 0 {
			out = append(out, m)
		}
	}
	sort.SliceStable(out, func(i, j int) bool {
		a, b := out[i], out[j]
		if a.Open != b.Open {
			return a.Open
		}
		if x, y := shares(a.Who, who), shares(b.Who, who); x != y {
			return x > y
		}
		if a.Used != b.Used {
			return a.Used < b.Used
		}
		return a.At.After(b.At)
	})
	if len(out) > limit {
		out = out[:limit]
	}
	return out
}

// school gives a new collection some scenes written by hand, so the brain has
// something to learn from on the first day. The user can delete them.
func school(s *State) {
	es, _ := defaults.ReadDir("skole")
	for _, f := range es {
		b, _ := defaults.ReadFile("skole/" + f.Name())
		head, text, _ := strings.Cut(strings.ReplaceAll(string(b), "\r\n", "\n"), "\n\n")
		x := Script{ID: s.id(), Good: true, School: true, Text: strings.TrimSpace(text), At: time.Now()}
		for _, l := range strings.Split(head, "\n") {
			k, v, _ := strings.Cut(l, ":")
			if k == "titel" {
				x.Title = strings.TrimSpace(v)
			} else if k == "hvem" {
				for _, w := range strings.Split(v, ",") {
					x.Who = append(x.Who, strings.TrimSpace(w))
				}
			}
		}
		s.Scripts = append(s.Scripts, x)
	}
}

// teach picks scenes the user has called good, for the brain to learn the tone
// from. The user's own come before those that came with the program, and those
// with the same characters before others. Among equals it is a throw of dice,
// so that the brain does not learn one scene by heart.
func teach(ss []Script, who []string, limit int) []string {
	var good []Script
	for _, s := range ss {
		if s.Good {
			good = append(good, s)
		}
	}
	rand.Shuffle(len(good), func(i, j int) { good[i], good[j] = good[j], good[i] })
	rank := func(s Script) int {
		n := 2 * shares(s.Who, who)
		if n > 0 && !s.School {
			n += 3
		}
		return n
	}
	sort.SliceStable(good, func(i, j int) bool { return rank(good[i]) > rank(good[j]) })
	out := []string{}
	for _, s := range good {
		t := s.Text
		if r := []rune(t); len(r) > 1200 {
			t = string(r[:1200])
			if i := strings.LastIndex(t, "\n"); i > 0 {
				t = t[:i]
			}
		}
		if out = append(out, t); len(out) == limit {
			break
		}
	}
	return out
}
