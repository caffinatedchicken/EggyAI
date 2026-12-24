package main

import (
	"encoding/json"
	"fmt"
	"regexp"
	"strings"
)

var moods = []string{"rolig", "sur", "glad", "forvirret", "hvisker", "hån", "håb", "ked", "stolt", "træt", "bange", "råber"}

const format = `Skriv KUN manuskriptet, ingen forklaring og ingen overskrift. Hver linje er én af disse:
NAVN (følelse): replik
[pause 2]
[lyd: noget tungt vælter]

Følelsen er ét af disse ord: %s.
Slut en replik med en bindestreg -, når den næste afbryder.

Sådan ser det ud (det er kun formen, brug ikke indholdet):
KOKKEN (stolt): Suppen er færdig. Den har stået siden-
TJENEREN (forvirret): Siden hvornår?
[pause 2]
KOKKEN (hvisker): ... Tirsdag.
[lyd: en ske falder på gulvet]
`

func moodList() string { return strings.Join(moods, ", ") }

func buildPrompt(figs []Figure, mem []Memory, example, idea string, lines int) (system, user string) {
	var b strings.Builder
	b.WriteString("Du skriver korte, sjove scener på dansk til en fjollet radiostation. Folk taler, som mennesker taler: korte replikker, halve sætninger, afbrydelser og pauser. Det sjove kommer af, hvem de er, ikke af vittigheder. Lad gerne scenen vende til sidst, så den bliver lidt rørende eller helt gal.\n\n")
	b.WriteString("Regler: Kun de personer, der står herunder, må tale. Brug deres navne præcis, som de er skrevet. Ingen rigtige, levende mennesker. Skriv dansk.\n\nPERSONER\n")
	for _, f := range figs {
		b.WriteString(strings.TrimSpace(f.Text) + "\n\n")
	}
	if len(mem) > 0 {
		b.WriteString("DET ER SKET FØR. Brug højst én eller to af dem, og kun hvis det passer. Den, der ikke var der, ved det ikke:\n")
		for _, m := range mem {
			s := "overstået"
			if m.Open {
				s = "stadig ikke løst"
			}
			fmt.Fprintf(&b, "- %s (var der: %s; %s)\n", m.What, strings.Join(m.Who, ", "), s)
		}
		b.WriteString("\n")
	}
	if example != "" {
		b.WriteString("EN SCENE, DER VAR GOD. Ram samme tone, men find på noget nyt:\n" + example + "\n\n")
	}
	fmt.Fprintf(&b, "FORM\n"+format, moodList())
	user = fmt.Sprintf("Skriv en scene på cirka %d linjer. Idéen er:\n%s", lines, idea)
	return b.String(), user
}

func memoryPrompt(text string, names []string) (string, string) {
	return `Du fører logbog over en radiostation. Læs scenen, og find højst 3 ting, der er værd at huske næste gang, for eksempel noget, der blev lovet, ødelagt, bestilt eller aldrig løst. Skriv kun, hvad der faktisk sker i scenen. Svar KUN med JSON på denne form:
{"minder":[{"hvad":"Grog bestilte hundrede pizzaer","hvem":["Grog"],"åben":true}]}
"åben" er true, hvis det ikke er løst endnu. "hvem" må kun være disse navne: ` + strings.Join(names, ", "), text
}

var (
	reThink = regexp.MustCompile(`(?s)<think>.*?(?:</think>|$)`)
	reFence = regexp.MustCompile("(?m)^\\s*```.*$")
	reLine  = regexp.MustCompile(`^\s*\**\s*([\p{L}\d][\p{L}\d .'-]{0,40}?)\s*\**\s*(?:[\(\[]\s*([^\)\]]{1,40}?)\s*[\)\]])?\s*\**\s*:\s*\**\s*(.+?)\s*$`)
	rePause = regexp.MustCompile(`(?i)^\s*[\[\(]\s*pause\s*:?\s*(\d+(?:[.,]\d+)?)?[^\]\)]*[\]\)]\s*$`)
	reSound = regexp.MustCompile(`(?i)^\s*[\[\(]\s*(?:lyd\s*:?\s*)?(.+?)\s*[\]\)]\s*$`)
)

// clean makes what a small model wrote into the one form that voices can read.
// It changes the form of a line, never the words that are spoken.
func clean(raw string, names []string) string {
	raw = reFence.ReplaceAllString(reThink.ReplaceAllString(raw, ""), "")
	raw = strings.ReplaceAll(raw, "\r\n", "\n")
	var out []string
	for _, l := range strings.Split(raw, "\n") {
		if strings.TrimSpace(l) == "" {
			continue
		}
		if m := rePause.FindStringSubmatch(l); m != nil {
			n := strings.ReplaceAll(m[1], ",", ".")
			if n == "" {
				n = "2"
			}
			out = append(out, "[pause "+n+"]")
			continue
		}
		if m := reLine.FindStringSubmatch(l); m != nil {
			for _, n := range names {
				if strings.EqualFold(m[1], n) {
					mood := "rolig"
					got := strings.ToLower(m[2])
					for _, x := range moods {
						if strings.Contains(got, x) {
							mood = x
							break
						}
					}
					l = fmt.Sprintf("%s (%s): %s", strings.ToUpper(n), mood, strings.Trim(m[3], "*"))
				}
			}
			out = append(out, strings.TrimSpace(l))
			continue
		}
		if m := reSound.FindStringSubmatch(l); m != nil {
			out = append(out, "[lyd: "+m[1]+"]")
			continue
		}
		out = append(out, strings.TrimSpace(l))
	}
	return strings.Join(out, "\n")
}

// check tells what a voice program would stumble over.
func check(text string, names []string) (lines int, odd []string) {
	odd = []string{}
	for i, l := range strings.Split(text, "\n") {
		if strings.TrimSpace(l) == "" || rePause.MatchString(l) || reSound.MatchString(l) {
			continue
		}
		m := reLine.FindStringSubmatch(l)
		if m == nil {
			odd = append(odd, fmt.Sprintf("Linje %d har ingen, der siger den", i+1))
			continue
		}
		ok := false
		for _, n := range names {
			ok = ok || strings.EqualFold(m[1], n)
		}
		if !ok {
			odd = append(odd, fmt.Sprintf("Linje %d: %s er ikke med på holdet", i+1, m[1]))
			continue
		}
		lines++
	}
	return
}

type found struct {
	What string   `json:"hvad"`
	Who  []string `json:"hvem"`
	Open bool     `json:"åben"`
}

// readMemories takes only what can be trusted: right form, and names that exist.
func readMemories(raw string, names []string) []found {
	raw = reThink.ReplaceAllString(raw, "")
	i, j := strings.Index(raw, "{"), strings.LastIndex(raw, "}")
	out := []found{}
	if i < 0 || j < i {
		return out
	}
	var v struct {
		M []found `json:"minder"`
	}
	if json.Unmarshal([]byte(raw[i:j+1]), &v) != nil {
		return out
	}
	for _, m := range v.M {
		m.What = strings.TrimSpace(m.What)
		who := []string{}
		for _, w := range m.Who {
			for _, n := range names {
				if strings.EqualFold(strings.TrimSpace(w), n) {
					who = append(who, n)
				}
			}
		}
		if m.What == "" || len([]rune(m.What)) > 200 || len(who) == 0 {
			continue
		}
		m.Who = who
		if out = append(out, m); len(out) == 3 {
			break
		}
	}
	return out
}
