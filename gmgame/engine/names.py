"""Realistic name generator for generated depth players. Deterministic given an RNG.
Blends U.S. and international pools; skips collisions with league names and a best-effort list of well-known real players."""
import random

US_FIRST = """Aaron Adrian Alec Andre Anthony Antonio Austin Avery Bennett Blake Brandon Brendan Brody Caleb Calvin Carter Cedric Chandler Charles Clay Cody Colby Cole Colin Connor Corey Dakari Dalen Damon Darius Darnell Darren DeAndre Dedric Deion Derek Deshawn Devin Devonte Dominic Donte Dorian Drew Dwight Eli Elijah Emmanuel Ethan Gabe Garrett Gavin Grant Gregory Harrison Hunter Isaac Jace Jakob Jamal Jared Jarrett Jaron Jarvis Javon Jaxon Jayce Jeremiah Jermaine Jerome Jevon Jimmy Jordan Josiah Julian Justin Kade Kai Kameron Keegan Kendrick Kenny Khalil Kobe Kofi Kyle Lamar Landry Langston Lonnie Malachi Marcel Marcus Mario Marquise Mason Maurice Micah Miles Mitchell Moses Nasir Nate Nathaniel Nolan Omari Orlando Pierce Quentin Quincy Rashaad Rashawn Reece Reggie Rhett Rico Rodney Roman Ronnie Russell Sam Seth Shane Sidney Silas Solomon Tariq Terrence Terrell Tevin Thaddeus Tobias Tre Trevon Trevor Tristan Tyree Tyrone Ulysses Vernon Wade Walker Wendell Wes Xavier Zachary Zane""".split()
US_LAST = """Abbott Adkins Alston Ashford Atwood Bagley Baptiste Barlow Beaumont Bellamy Bingham Blackwell Boone Bowers Bradshaw Brantley Briggs Burkhart Burnett Calloway Cartwright Chastain Coburn Colquitt Cordell Dalton Dawkins Delaney Dillard Dorsey Eastman Ellery Ellison Fairley Farrow Fenwick Fitch Gaither Garrison Gaskins Gilchrist Goodwin Granger Hadley Halloran Hargrove Hartwell Hendry Holloway Huxley Jessup Keller Kincaid Kirkland Lathan Lockhart Lyles Maddox Marlowe Mathis Merritt Mosley Moultrie Nesbitt Oakes Orr Overton Pettigrew Pruitt Quarles Radcliffe Rawls Redmond Rowley Sanderson Satterfield Sheffield Sinclair Slater Tolliver Treadwell Underhill Vance Vickers Wadsworth Whitlock Whitfield Winslow Yarbrough Yates Zeller""".split()
INTL = {
 'fr': ("Théo Mathis Axel Nolan Enzo Hugo Lucas Maxime Baptiste Rayan Killian Tidjane Mamadou Youssouf".split(), "Moreau Lefèvre Delmas Marchand Dubois Fontaine Aubert Cissé Diakité Traoré Roussel Vasseur Perrin Tanguy".split()),
 'es': ("Álvaro Iván Joaquín Rubén Sergio Hugo Adrià Nacho Marc Pau Dario Ismael".split(), "Navarro Ibáñez Cortés Lorenzo Segura Montero Quintana Rey Salvador Villalba Arroyo Bosch".split()),
 'de': ("Moritz Jonas Lennart Florian Nils Tim Fabian Leon Niklas Maximilian".split(), "Brandt Keller Vogel Hartmann Engel Wendt Kessler Lorenz Seidel Brandl".split()),
 'bal': ("Nemanja Stefan Lazar Nikola Vuk Matija Dragan Filip Ognjen Bogdan Mihailo Luka".split(), "Petrović Radović Jovanović Marković Stanišić Vukašinović Obradović Zlatanović Kovačević Ilić Bajić".split()),
 'lt': ("Tomas Mantas Rokas Dovydas Arnas Ignas Lukas Paulius".split(), "Kazlauskas Petrauskas Jankūnas Butkus Vaitkus Rimkus Grigonis Stankevičius".split()),
 'ng': ("Chidi Obinna Tunde Kelechi Femi Emeka Ifeanyi Uche Seun Chukwuemeka".split(), "Okafor Adeyemi Balogun Nwosu Eze Adebayo Okonkwo Ogunleye Olawale Onuoha".split()),
 'au': ("Lachlan Mitch Callum Jaxon Riley Hayden Brodie Kieran".split(), "McAllister Tindall Hurley Whitehead Gallagher Pemberton Keogh Dunne".split()),
 'tr': ("Emre Kerem Berkay Arda Efe Yiğit Cem Barış".split(), "Aydın Demirci Karaca Özkan Yücel Tekin Erdem Sezer".split()),
 'ca': ("Brayden Nic Liam Cohen Ryder Callan Tristan Dawson".split(), "Beaulieu Gagnon Thibodeau Ferland Lachance Mercer Stoddart Tremblay".split()),
 'br': ("Thiago Matheus Rafael Gustavo Lucca Davi Caio".split(), "Almeida Barbosa Cardoso Teixeira Figueiredo Moura Rezende".split()),
}
# Best-effort blacklist of well-known real player names; cannot be exhaustive.
REAL = {x.lower() for x in """Jalen Williams|Jaylen Brown|Josh Hart|Josh Green|Marcus Smart|Jalen Green|Jalen Brunson|Jalen Johnson|Jalen Suggs|Jaden Ivey|Jaden McDaniels|Jabari Smith|Jabari Walker|Derrick White|Derrick Rose|Tyrese Haliburton|Tyrese Maxey|Tyler Herro|Austin Reaves|Cade Cunningham|Evan Mobley|Franz Wagner|Moritz Wagner|Jordan Poole|Jordan Clarkson|Kyle Kuzma|Kyle Lowry|Devin Booker|Devin Vassell|Isaiah Hartenstein|Isaiah Stewart|Isaiah Joe|Caleb Martin|Cody Martin|Cole Anthony|Collin Sexton|Immanuel Quickley|Miles Bridges|Mitchell Robinson|Mason Plumlee|Mason Jones|Nolan Traore|Quentin Grimes|Reggie Jackson|Shane Battier|Terrence Ross|Trevor Ariza|Trey Murphy|Tre Jones|Tre Mann|Tristan Thompson|Xavier Tillman|Zach LaVine|Zach Collins|Zion Williamson|Marcus Morris|Marcus Sasser|Jarrett Allen|Jared McCain|Jamal Murray|Jamal Crawford|Anthony Edwards|Anthony Davis|Aaron Gordon|Aaron Wiggins|Aaron Holiday|Dorian Finney-Smith|Donte DiVincenzo|Derek Lively|Gabe Vincent|Grant Williams|Harrison Barnes|Hunter Tyson|Isaac Okoro|Jeremiah Robinson-Earl|Jerome Robinson|Justin Holiday|Josiah-Jordan James|Kenny Lofton|Kendrick Nunn|Khalil Whitney|Landry Shamet|Malachi Flynn|Mario Hezonja|Maurice Harkless|Micah Potter|Nathaniel Hackett|Rhett Lewis|Rodney Hood|Russell Westbrook|Sam Hauser|Seth Curry|Wendell Carter|Walker Kessler|Xavier Moon|Zachary LaVine|Kai Jones|Mitchell Marsh|Miles McBride|Dalen Terry|Darius Garland|Darius Bazley|Devonte Graham|Eli Ndiaye|Ethan Thompson|Jakob Poeltl|Julian Champagnie|Julian Strawther|Kameron Taylor|Colby Jones|Colin Castleton|Connor Pelle""".split('|')}

def make_name(rng, taken):
    for _ in range(200):
        if rng.random() < 0.72: f, l = rng.choice(US_FIRST), rng.choice(US_LAST)
        else:
            fp, lp = INTL[rng.choice(list(INTL))]; f, l = rng.choice(fp), rng.choice(lp)
        n = f"{f} {l}"
        if n.lower() in REAL or n in taken: continue
        if rng.random() < 0.04: n += rng.choice([' Jr.', ' II'])
        if n in taken: continue
        return n
    for _ in range(500):                                   # pool exhausted (very long leagues): add a middle initial, then a generational suffix
        f, l = rng.choice(US_FIRST), rng.choice(US_LAST); n = f"{f} {rng.choice('ABCDEFGHJKLMNPRSTWY')}. {l}"
        if n not in taken and n.lower() not in REAL: return n
    return f"{rng.choice(US_FIRST)} {rng.choice(US_LAST)} {rng.choice(['II', 'III', 'IV'])}"
