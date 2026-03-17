

import json
import os
import re
import math
import numpy as np

def snake_to_camel(name):
    return re.sub(r'_([a-z])', lambda m: m.group(1).upper(), name)

def transform_submissions():
    # Load combined data from rds_export.json
    export_file = "rds_export.json"
    if not os.path.exists(export_file):
        print(f"Error: {export_file} not found")
        return

    with open(export_file, "r", encoding="utf-8") as f:
        rds = json.load(f)
        
    def get_data(table_name):
        return rds.get(table_name, {}).get("data", [])

    contents = get_data("contents")
    content_genres = get_data("content_genres")
    content_countries = get_data("content_countries")
    content_languages = get_data("content_languages")
    
    crew_assignments = get_data("content_crew_assignments")
    crew_assignment_roles = get_data("content_crew_assignment_roles")
    crew_members = {m["id"]: m for m in get_data("crew_members")}
    crew_roles = {r["id"]: r for r in get_data("crew_roles")}

    # Pre-process genres
    genres_map = {}
    for cg in content_genres:
        cid = cg.get("content_id")
        if cid not in genres_map:
            genres_map[cid] = []
        genres_map[cid].append(cg.get("genre_id"))
        
    # Pre-process countries (take first since countryId is a single ref in schema)
    countries_map = {}
    for cc in content_countries:
        cid = cc.get("content_id")
        if cid not in countries_map:
            countries_map[cid] = cc.get("country_id")
            
    # Pre-process languages
    langs_map = {}
    for cl in content_languages:
        cid = cl.get("content_id")
        if cid not in langs_map:
            langs_map[cid] = cl.get("language_id")

    # Map roles to categories
    # director -> directors, producer -> producers, actor/key cast -> actors, else -> other
    def get_role_category(role_name):
        name = str(role_name).lower() if role_name else ""
        if "director" in name:
            return "directors"
        elif "producer" in name:
            return "producers"
        elif "actor" in name or "cast" in name:
            return "actors"
        return "other"
            
    # Pre-process crew assignments
    # assignment -> roles
    asm_roles = {}
    for ar in crew_assignment_roles:
        aid = ar.get("assignment_id")
        if aid not in asm_roles:
            asm_roles[aid] = []
        asm_roles[aid].append(ar.get("role_id"))
        
    crew_map = {}
    for ca in crew_assignments:
        cid = ca.get("content_id")
        aid = ca.get("id")
        cm_id = ca.get("crew_member_id")
        
        member = crew_members.get(cm_id, {})
        m_roles = asm_roles.get(aid, [])
        
        if cid not in crew_map:
            crew_map[cid] = {"actors": [], "directors": [], "producers": [], "other": []}
            
        for r_id in m_roles:
            role_obj = crew_roles.get(r_id, {})
            r_name = role_obj.get("name", "Unknown Role")
            cat = get_role_category(r_name)
            
            # Missing fields to null
            def clean_val(val):
                if val is None or (isinstance(val, float) and math.isnan(val)):
                    return None
                return val
            
            crew_map[cid][cat].append({
                "_id": cm_id,
                "fullName": clean_val(member.get("name")),
                "biography": clean_val(member.get("biography")),
                "imageUrl": clean_val(member.get("profile_picture")),
                "instagramUrl": clean_val(member.get("instagram_url")),
                "role": r_name
            })
            
    # Now build submissions
    submissions = []
    film_enquiries = []
    
    # helper for clean nulls
    def clean_val(val):
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return None
        return val
        
    for c in contents:
        cid = c.get("id")
        sub = {
            "_id": cid,
            "title": clean_val(c.get("title")),
            "synopsis": clean_val(c.get("synopsis")),
            "releaseDate": clean_val(c.get("release_date")),
            "distributor": clean_val(c.get("distributor")),
            "productionHouse": clean_val(c.get("production_house")),
            "contentTypeId": clean_val(c.get("content_type_id")),
            "landscapeImageUrl": clean_val(c.get("landscape_image_url")),
            "potraitImageUrl": clean_val(c.get("portrait_image_url")),
            "genreIds": genres_map.get(cid, []),
            "countryId": countries_map.get(cid, None),
            "languageId": langs_map.get(cid, None),
            "crew": crew_map.get(cid, {"actors": [], "directors": [], "producers": [], "other": []}),
            "__v": 0
        }
        submissions.append(sub)
        
        # Film Enquiries
        fe = {
            "_id": cid,
            "title": clean_val(c.get("title")),
            "synopsis": clean_val(c.get("synopsis")),
            "releaseDate": clean_val(c.get("release_date")),
            "distributor": clean_val(c.get("distributor")),
            "productionHouse": clean_val(c.get("production_house")),
            "contentType": clean_val(c.get("content_type_id")),
            "genreIds": genres_map.get(cid, []),
            "country": countries_map.get(cid, None),
            "language": langs_map.get(cid, None),
            "createdAt": clean_val(c.get("created_at")),
            "updatedAt": clean_val(c.get("updated_at")),
            "email": None,
            "name": None,
            "role": None,
            "trailerUrl": None,
            "__v": 0
        }
        film_enquiries.append(fe)
        
    output_dir = "mongo"
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "submissions.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(submissions, f, indent=2, ensure_ascii=False)
        
    print(f"Generated {out_path} with {len(submissions)} records.")

    fe_out_path = os.path.join(output_dir, "filmenquiries.json")
    with open(fe_out_path, "w", encoding="utf-8") as f:
        json.dump(film_enquiries, f, indent=2, ensure_ascii=False)
        
    print(f"Generated {fe_out_path} with {len(film_enquiries)} records.")

def transform_nominations():
    export_file = "rds_export.json"
    if not os.path.exists(export_file):
        return

    with open(export_file, "r", encoding="utf-8") as f:
        rds = json.load(f)
        
    def get_data(table_name):
        return rds.get(table_name, {}).get("data", [])
        
    def clean_val(val):
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return None
        return val

    sql_submissions = get_data("submissions")
    nominations = []
    
    for s in sql_submissions:
        # Nominations are based on submissions but only if they might be nominations? Will just generate one for each or filter?
        # User said: SQL submissions table with award_category_id, crew_member_id, winner → nominations
        nom = {
            "_id": s.get("id"),
            "submissionId": clean_val(s.get("content_id")),
            "crewMemberId": clean_val(s.get("crew_member_id")),
            "awardCategoryId": clean_val(s.get("award_category_id")),
            "isWinner": bool(s.get("winner")) if clean_val(s.get("winner")) is not None else False,
            "year": int(s.get("submission_year")) if clean_val(s.get("submission_year")) is not None else None,
            "__v": 0
        }
        nominations.append(nom)
        
    output_dir = "mongo"
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "nominations.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(nominations, f, indent=2, ensure_ascii=False)
        
    print(f"Generated {out_path} with {len(nominations)} records.")


def transform_remaining():
    export_file = "rds_export.json"
    if not os.path.exists(export_file):
        return

    with open(export_file, "r", encoding="utf-8") as f:
        rds = json.load(f)
        
    def get_data(table_name):
        return rds.get(table_name, {}).get("data", [])
        
    def clean_val(val):
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return None
        return val

    output_dir = "mongo"
    os.makedirs(output_dir, exist_ok=True)

    # 1. submissiongenres
    sql_genres = get_data("content_genres")
    submission_genres = []
    for g in sql_genres:
        sg = {
            "_id": g.get("id"),
            "genreId": clean_val(g.get("genre_id")),
            "submissionId": clean_val(g.get("content_id")),
            "__v": 0
        }
        submission_genres.append(sg)
        
    out_sg = os.path.join(output_dir, "submissiongenres.json")
    with open(out_sg, "w", encoding="utf-8") as f:
        json.dump(submission_genres, f, indent=2, ensure_ascii=False)
    print(f"Generated {out_sg} with {len(submission_genres)} records.")

    # 2. crewmembers
    sql_cm = get_data("crew_members")
    crew_members = []
    for c in sql_cm:
        cm = {
            "_id": c.get("id"),
            "name": clean_val(c.get("name")),
            "biography": clean_val(c.get("biography")),
            "description": clean_val(c.get("description")),
            "instagramUrl": clean_val(c.get("instagram_url")),
            "profilePicture": clean_val(c.get("profile_picture")),
            "__v": 0
        }
        crew_members.append(cm)
        
    out_cm = os.path.join(output_dir, "crewmembers.json")
    with open(out_cm, "w", encoding="utf-8") as f:
        json.dump(crew_members, f, indent=2, ensure_ascii=False)
    print(f"Generated {out_cm} with {len(crew_members)} records.")

    # 3. crewassignments
    sql_ca = get_data("content_crew_assignments")
    sql_car = get_data("content_crew_assignment_roles")
    
    # map assignment roles
    # format: assignment_id -> list of role_ids
    asm_roles = {}
    for ar in sql_car:
        aid = ar.get("assignment_id")
        if aid not in asm_roles:
            asm_roles[aid] = []
        asm_roles[aid].append(ar.get("role_id"))
        
    crew_assignments = []
    _generated_id = 1
    for ca in sql_ca:
        aid = ca.get("id")
        roles = asm_roles.get(aid, [])
        # In case an assignment has multiple roles, generate an entry for each role
        for rid in roles:
            ca_docs = {
                "_id": aid if len(roles) == 1 else _generated_id,
                "crewMemberId": clean_val(ca.get("crew_member_id")),
                "crewRoleId": clean_val(rid),
                "submissionId": clean_val(ca.get("content_id")),
                "__v": 0
            }
            if len(roles) > 1:
                _generated_id += 1
            else:
                _generated_id = max(_generated_id, aid + 1)
            crew_assignments.append(ca_docs)

    out_ca = os.path.join(output_dir, "crewassignments.json")
    with open(out_ca, "w", encoding="utf-8") as f:
        json.dump(crew_assignments, f, indent=2, ensure_ascii=False)
    print(f"Generated {out_ca} with {len(crew_assignments)} records.")

table_map = {
    "award_categories": "awardcategories",
    "content_types": "contenttypes",
    "countries": "countries",
    "crew_roles": "crewroles",
    "genres": "genres",
    "languages": "languages",
    "user_entity": "users"
}

def transform_files():
    # Load NoSQL schema
    schema_path = "nosql schema.json"
    if not os.path.exists(schema_path):
        print(f"Schema file not found at {schema_path}")
        return

    with open(schema_path, "r", encoding="utf-8") as f:
        schema_data = json.load(f)
    
    collections = schema_data.get("collections", {})

    input_dir = "rds_json_exports"
    if not os.path.exists(input_dir):
        input_dir = "." # fallback
        
    output_dir = "mongo"
    os.makedirs(output_dir, exist_ok=True)

    for rds_table, mongo_coll in table_map.items():
        input_file = os.path.join(input_dir, f"{rds_table}.json")
        output_file = os.path.join(output_dir, f"{mongo_coll}.json")
        
        if os.path.exists(output_file):
            print(f"Skipping {mongo_coll}.json as it already exists in the '{output_dir}' folder.")
            continue

        if not os.path.exists(input_file):
            print(f"Input file not found: {input_file}. Trying to search in combined rds_export...")
            # If not in separate files, check if there's a big combined file
            if os.path.exists("rds_export.json"):
                with open("rds_export.json", "r", encoding="utf-8") as rf:
                    big_data = json.load(rf)
                    if rds_table in big_data:
                        rds_data = big_data[rds_table]
                    else:
                        continue
            else:
                continue
        else:
            with open(input_file, "r", encoding="utf-8") as f:
                rds_data = json.load(f)

        rows = rds_data.get("data", []) if isinstance(rds_data, dict) and "data" in rds_data else rds_data
        if not isinstance(rows, list):
            rows = []
            
        # Specific relations preprocessing for users
        user_roles_map = {}
        if rds_table == "user_entity":
            roles_file = os.path.join(input_dir, "user_entity_roles.json")
            if not os.path.exists(roles_file) and os.path.exists("rds_export.json"):
                with open("rds_export.json", "r", encoding="utf-8") as rf:
                    big_data = json.load(rf)
                    if "user_entity_roles" in big_data:
                        r_data = big_data["user_entity_roles"].get("data", [])
                        for r in r_data:
                            uid = r.get("user_entity_id")
                            if uid not in user_roles_map:
                                user_roles_map[uid] = []
                            user_roles_map[uid].append(r.get("roles"))
            elif os.path.exists(roles_file):
                with open(roles_file, "r", encoding="utf-8") as rf:
                    r_data = json.load(rf).get("data", [])
                    for r in r_data:
                        uid = r.get("user_entity_id")
                        if uid not in user_roles_map:
                            user_roles_map[uid] = []
                        user_roles_map[uid].append(r.get("roles"))
        
        # Get schema properties for this collection
        schema_key = f"test.{mongo_coll}"
        coll_schema = collections.get(schema_key, {}).get("jsonSchema", {}).get("properties", {})
        allowed_keys = set(coll_schema.keys())

        transformed_data = []
        for row in rows:
            new_row = {}
            if "id" in row:
                new_row["_id"] = row.get("id")
            
            # Additional logic for users
            if rds_table == "user_entity":
                if "id" in row:
                    uid = row["id"]
                    roles = user_roles_map.get(uid, [])
                    # Usually picking the first role or join
                    if roles:
                        # e.g., mapping USER/ADMIN or joining
                        new_row["role"] = ", ".join(roles) if len(roles) > 1 else roles[0]
                    else:
                        new_row["role"] = "USER"
                if "bio" not in row:
                    new_row["bio"] = None
                if "profile_picture" not in row and "profilePicture" not in row:
                    new_row["profilePicture"] = None
                new_row["__v"] = 0
            
            for k, v in row.items():
                if k == "id":
                    continue
                
                # Special fields override for users (like name -> fullName if needed)
                # Wait, does user_entity have `name` and target `fullName`?
                if rds_table == "user_entity" and k == "name":
                    camel_k = "fullName"
                else:
                    camel_k = snake_to_camel(k)
                
                # Keep fields that are in the NoSQL schema
                if camel_k in allowed_keys:
                    new_row[camel_k] = v
                elif k in allowed_keys:
                    new_row[k] = v
                    
            transformed_data.append(new_row)

        with open(output_file, "w", encoding="utf-8") as f:

            json.dump(transformed_data, f, indent=2, ensure_ascii=False)
            
        print(f"Transformed {rds_table} -> {output_file} ({len(transformed_data)} records mapped to NoSQL schema keys only)")

if __name__ == '__main__':
    transform_files()
    transform_submissions()
    transform_nominations()
    transform_remaining()


